# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
import logging
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from app.config import settings
from app.core import llm
from app.core.llm import get_chat_model
from app.core.prompts import INTENT_CLASSIFY_PROMPT, TURN_ANALYSIS_PROMPT

logger = logging.getLogger(__name__)

INTENTS = ("物流", "订单", "商品咨询", "退款退货", "售后", "投诉", "人工", "闲聊", "其他")
V2_INTENTS = (
    "物流", "订单", "商品咨询", "退款申请", "退货进度",
    "保修维修", "投诉", "人工", "闲聊", "其他",
)

V2IntentLiteral = Literal[
    "物流", "订单", "商品咨询", "退款申请", "退货进度",
    "保修维修", "投诉", "人工", "闲聊", "其他",
]


class _Intent(BaseModel):
    intent: Literal["物流", "订单", "商品咨询", "退款退货", "售后", "投诉", "人工", "闲聊", "其他"] = Field(
        description="九类意图之一")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="判断把握 0-1")


class TurnAnalysis(BaseModel):
    resolved_query: str = Field(description="指代消解后的完整问题")
    intents: list[V2IntentLiteral] = Field(default_factory=lambda: ["其他"], description="本轮包含的全部意图,主意图在前")
    confidence: float = Field(default=0.7, ge=0.0, le=1.0, description="整体判断把握")
    high_emotion: bool = Field(default=False, description="是否包含明显不满/抱怨/投诉情绪")
    expanded_keywords: list[str] = Field(default_factory=list, description="检索同义扩展词")


_PRONOUN_HINTS = ("它", "这个", "那个", "这单", "那单", "这笔", "那笔", "上面", "刚才")


async def _try_classifier_fastpath(query: str, history: str) -> dict | None:
    """可选快路径: 无历史指代且开启开关时, 尝试用 ch10 本地 ONNX 分类器毫秒级判定。"""
    if not settings.classifier_fastpath_enabled:
        return None
    if history and any(p in query for p in _PRONOUN_HINTS):
        return None
    try:
        async with httpx.AsyncClient(timeout=0.3) as client:
            resp = await client.post(f"{settings.classifier_url}/classify", json={"text": query})
            resp.raise_for_status()
            data = resp.json()
        conf = float(data.get("confidence", 0.0))
        label = str(data.get("label", ""))
        if conf >= settings.classifier_fastpath_threshold and label in ("闲聊", "其他"):
            return {
                "resolved_query": query,
                "intents": [label],
                "intent": label,
                "confidence": conf,
                "high_emotion": False,
                "expanded_keywords": [],
                "fastpath": True,
            }
    except Exception:
        logger.debug("ONNX 分类器快路径不可用,回落 LLM 分析", exc_info=True)
    return None


async def analyze_turn(query: str, history: str = "") -> dict:
    """v2.0 change-03: 单次调用合并指代消解 + 多标签意图 + 情绪标记 + 检索扩展词。"""
    fast = await _try_classifier_fastpath(query, history)
    if fast is not None:
        return fast
    model = llm.structured(TurnAnalysis, slot="intent")
    try:
        r: TurnAnalysis = await (TURN_ANALYSIS_PROMPT | model).ainvoke(
            {"query": query, "history": history or "(无)"})
    except Exception:
        logger.warning("analyze_turn 失败,回落保守兜底 query=%r", query, exc_info=True)
        return {
            "resolved_query": query,
            "intents": ["其他"],
            "intent": "其他",
            "confidence": 0.0,
            "high_emotion": False,
            "expanded_keywords": [],
            "fastpath": False,
        }
    valid_intents = [i for i in (r.intents or []) if i in V2_INTENTS] or ["其他"]
    # 去重保序
    deduped = list(dict.fromkeys(valid_intents))
    return {
        "resolved_query": (r.resolved_query or "").strip() or query,
        "intents": deduped,
        "intent": deduped[0],
        "confidence": float(r.confidence),
        "high_emotion": bool(r.high_emotion or ("投诉" in deduped)),
        "expanded_keywords": [k.strip() for k in (r.expanded_keywords or []) if k and k.strip()][:5],
        "fastpath": False,
    }


async def classify(query: str, history: str = "") -> dict:
    """九类意图 + confidence(ch08 增「人工」:明确要求建工单/转人工)。扁平字段避开 glm 嵌套 502;
    解析失败/越界 → 归「其他」(最保守兜底,替换 ch05 的回退闲聊)。
    模型默认走 settings.intent_model(空则回落 chat_model)——先求准。"""
    model = llm.structured(_Intent, slot="intent")
    try:
        r: _Intent = await (INTENT_CLASSIFY_PROMPT | model).ainvoke(
            {"query": query, "history": history or "(无)"})
    except Exception:
        return {"intent": "其他", "confidence": 0.0}
    intent = r.intent if r.intent in INTENTS else "其他"
    return {"intent": intent, "confidence": float(r.confidence)}
