# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
"""ch09 数据飞轮流水线:问题标准化 + 查重(模型一次输出,README 形状)→ 待审队列。

批处理语义(用户拍板:定时批处理,不做近实时):
- 游标 = low_confidence_questions.matched_review_id IS NULL,处理完回写,天然幂等可重跑;
- 串行逐条:同批同义问题第二条能命中第一条刚建的行,不重复建缺口;
- 命中任何状态的候选都只累加 occurrence_count(驳回即终审,不复活);
- 解析失败/幻觉 id:该条跳过并告警,游标留在原地下轮重试。
"""
import logging
import math
from collections import Counter

from pydantic import BaseModel, Field

from app.config import settings
from app.core import llm
from app.core.llm import get_chat_model
from app.core.prompts import FLYWHEEL_NORMALIZE_PROMPT
from app.db import repository

logger = logging.getLogger(__name__)


def _char_bigrams(text: str) -> Counter:
    cleaned = "".join(ch for ch in (text or "").lower() if not ch.isspace())
    if len(cleaned) < 2:
        return Counter([cleaned]) if cleaned else Counter()
    # 同时纳入单字与双字 n-gram,兼容中文短问句与同义词(如 邮费/免邮费)
    grams = list(cleaned) + [cleaned[i:i + 2] for i in range(len(cleaned) - 1)]
    return Counter(grams)


def _cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b[k] for k, v in a.items() if k in b)
    if dot == 0:
        return 0.0
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def select_dedup_candidates(
    raw_question: str,
    all_candidates: list[dict],
    top_k: int = 10,
) -> list[dict]:
    """v2.0 change-06 两阶段查重粗排: 不再硬截断前 200 条,从全量候选中召回 Top-K 最相似项给 LLM 精确判重。"""
    if len(all_candidates) <= top_k:
        return list(all_candidates)
    q_vec = _char_bigrams(raw_question)
    scored = sorted(
        all_candidates,
        key=lambda c: _cosine(q_vec, _char_bigrams(c.get("normalized_question", ""))),
        reverse=True,
    )
    return scored[:top_k]


class NormalizeResult(BaseModel):
    normalized_question: str = Field(description="FAQ 式标准问题")
    matched_question_id: int | None = Field(default=None, description="命中候选 id,无同类为 null")
    ai_suggested_answer: str = Field(default="", description="示例答案备查")


def _chain():
    return FLYWHEEL_NORMALIZE_PROMPT | llm.structured(NormalizeResult)


async def normalize_and_match(raw_question: str, candidates: list[dict]) -> NormalizeResult:
    """一次模型调用输出 {normalized_question, matched_question_id, ai_suggested_answer}。"""
    cand_text = "\n".join(
        f"- id={c['id']}: {c['normalized_question']}" for c in candidates) or "(无候选)"
    return await _chain().ainvoke({"raw_question": raw_question, "candidates": cand_text})


async def process_pending(limit: int = 50, top_k_candidates: int = 10) -> dict:
    """扫未归并的池内问题,逐条两阶段查重(全量粗排 Top-K → LLM 精判),写待审队列并回写归并落点。"""
    rows = await repository.fetch_unmatched_low_conf(limit)
    stats = {"processed": 0, "merged": 0, "created": 0, "skipped": 0, "reopened": 0}
    for row in rows:
        all_candidates = await repository.list_review_candidates(limit=2000)
        candidates = select_dedup_candidates(row.raw_question, all_candidates, top_k=top_k_candidates)
        try:
            r = await normalize_and_match(row.raw_question, candidates)
        except Exception:
            logger.warning("flywheel 标准化失败 lcq=%s(跳过,下轮重试)", row.id, exc_info=True)
            stats["skipped"] += 1
            continue
        mid = r.matched_question_id
        if mid is not None:
            matched = next((c for c in candidates if c["id"] == mid), None)
            if matched is None:
                logger.warning("flywheel 幻觉 id=%s lcq=%s(候选里不存在,跳过下轮重试)", mid, row.id)
                stats["skipped"] += 1
                continue
            await repository.increment_occurrence(mid)
            # v2.0 change-06: 已驳回项高频爆发达到阈值时自动重开为「待审」
            new_count = int(matched.get("occurrence_count", 0)) + 1
            if matched.get("review_status") == "驳回" and new_count >= settings.flywheel_reopen_threshold:
                if await repository.reopen_review_item(mid):
                    stats["reopened"] += 1
                    logger.info("flywheel 高频已驳回项重开 review=%s count=%s", mid, new_count)
            review_id = mid
            stats["merged"] += 1
        else:
            review_id = await repository.insert_review_item(
                r.normalized_question, r.ai_suggested_answer or None)
            stats["created"] += 1
        await repository.set_matched_review(row.id, review_id)
        stats["processed"] += 1
        logger.info("flywheel lcq=%s → review=%s(%s)", row.id, review_id,
                    "归并" if mid is not None else "新建")
    return stats
