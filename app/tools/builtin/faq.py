# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
import json
import logging
from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool
from pydantic import BaseModel, Field

from app.config import settings
from app.core import query_understanding, retrieval, selfcheck
from app.core.confidence import compute_evidence_confidence, snapshot_from_hits
from app.db import repository
from app.tools import registry

logger = logging.getLogger(__name__)


class FaqInput(BaseModel):
    keyword: str = Field(description="用户咨询的政策/规则/操作类问题(可用原话)")
    category: str | None = Field(default=None, description="可选:按品类过滤,如『运费』『退货』『商品手册』")
    conversation_id: Annotated[int | None, InjectedToolArg] = None


async def _record_low_conf(conversation_id: int | None, raw_question: str,
                           source: str, reason: str, snapshot: list) -> None:
    try:
        await repository.insert_low_confidence(
            conversation_id, raw_question, source, reason, retrieved_chunks=snapshot)
    except Exception:
        logger.warning("query_faq 低置信落池失败(不影响回复) q=%r", raw_question, exc_info=True)


@tool(args_schema=FaqInput)
async def query_faq(
    keyword: str,
    category: str | None = None,
    conversation_id: Annotated[int | None, InjectedToolArg] = None,
) -> dict:
    """查询常见问题/政策知识库(混合检索+重排)。用于政策、规则、时效、费用、商品手册等通用问题。
    返回带编号证据供作答引用;证据不足时返回 sufficient=False,请据此向用户拒答。"""
    u = await query_understanding.understand(keyword)
    query = u["standard"]
    bm25_text = query + (" " + " ".join(u["expanded"]) if u["expanded"] else "")

    hits = await retrieval.search_knowledge(
        query, strategy="hybrid_rerank", category=category, bm25_text=bm25_text)

    if category and (not hits or hits[0]["rerank_score"] < settings.rerank_min_score):
        hits = await retrieval.search_knowledge(
            query, strategy="hybrid_rerank", category=None, bm25_text=bm25_text)

    # v2.0 change-03: 与知识路统一四信号置信度闸(0.26)与低置信落池口径
    conf = compute_evidence_confidence(hits)
    snapshot = snapshot_from_hits(hits)
    if not hits or conf.score < settings.evidence_confidence_threshold:
        reason = f"evidence_confidence={conf.score:.3f} signals={json.dumps(conf.signals, ensure_ascii=False)}"
        await _record_low_conf(conversation_id, keyword, "retrieval_low_conf", reason, snapshot)
        return {"sufficient": False, "source": "retrieval_low_conf",
                "reason": f"检索证据不足(conf={conf.score:.3f})", "citations": []}

    ev_texts = [f"{h['question']} {h['answer']}" for h in hits]
    chk = await selfcheck.check_sufficient(query, ev_texts)
    if not chk["useful"]:
        reason = f"evidence_confidence={conf.score:.3f} self_check={chk['reason']}"
        await _record_low_conf(conversation_id, keyword, "self_check", reason, snapshot)
        return {"sufficient": False, "source": "self_check",
                "reason": chk["reason"], "citations": []}

    arranged = retrieval.arrange_head_tail(hits)
    citations = [
        {"n": i + 1, "id": h["id"], "section_path": h["section_path"],
         "question": h["question"], "answer": h["answer"], "content_type": h["content_type"]}
        for i, h in enumerate(arranged)
    ]
    evidence = "\n".join(f"[{c['n']}] {c['question']}: {c['answer']}" for c in citations)
    return {"sufficient": True, "evidence": evidence, "citations": citations}


# query_faq 走 RAG 管线(改写+混合检索+重排+自评,多次上游往返):远慢于默认 5s 给 30s;
# 超时多为上游慢而非瞬时抖动,重试大概率仍超时纯烧时间 → max_retries=0(沿 ch05 NO_RETRY 的理由)
registry.register(registry.spec_from_langchain_tool(
    query_faq, source="builtin", timeout=30.0, max_retries=0, inject_conversation=True))
