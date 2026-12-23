"""v2.0 change-03 多标签复合意图路由、情绪安抚与统一检索闸门规格测试。

严格对照 openspec/changes/change-03-multi-intent-hybrid-routing/specs/intent-and-rag/spec.md。
"""
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import HumanMessage

from app.core.prompts import EMPATHY_HINT
from app.graph import nodes
from app.graph.routing import route_by_intent
from app.tools.builtin import faq


def test_multi_intent_and_emotion_routing():
    """Scenario: 带情绪复合诉求不走纯投诉截断;保修与退货进度走 business"""
    # 投诉 + 物流 + 商品咨询 → hybrid_prefetch
    assert route_by_intent({"intents": ["投诉", "物流", "商品咨询"], "intent": "投诉"}) == "hybrid_prefetch"
    # 投诉 + 单一物流 → business (带 high_emotion 注入安抚)
    assert route_by_intent({"intents": ["投诉", "物流"], "intent": "投诉"}) == "business"
    # 纯投诉 → escalate
    assert route_by_intent({"intents": ["投诉"], "intent": "投诉"}) == "escalate"
    # 保修维修 / 退货进度 → business (不再误入 refund_flow)
    assert route_by_intent({"intents": ["保修维修"], "intent": "保修维修"}) == "business"
    assert route_by_intent({"intents": ["退货进度"], "intent": "退货进度"}) == "business"
    # 明确退款申请 → refund_flow
    assert route_by_intent({"intents": ["退款申请"], "intent": "退款申请"}) == "refund_flow"
    # change-16 收敛：纯业务多标签直走 business，订单+退款申请强制走 refund_flow
    assert route_by_intent({"intents": ["订单", "物流"], "intent": "物流"}) == "business"
    assert route_by_intent({"intents": ["订单", "保修维修"], "intent": "保修维修"}) == "business"
    assert route_by_intent({"intents": ["订单", "人工"], "intent": "人工"}) == "business"
    assert route_by_intent({"intents": ["订单", "退款申请"], "intent": "退款申请"}) == "refund_flow"
    # 真正跨知识+业务 → 保持 hybrid_prefetch
    assert route_by_intent({"intents": ["订单", "商品咨询"], "intent": "订单"}) == "hybrid_prefetch"


def test_turn_context_injects_empathy_when_high_emotion():
    ctx = nodes._turn_context({"high_emotion": True, "evidence": "[1] 满99包邮"})
    assert EMPATHY_HINT.strip() in ctx
    assert "满99包邮" in ctx


@pytest.mark.asyncio
async def test_retrieve_knowledge_uses_resolved_query_not_raw_text(monkeypatch):
    """Scenario: 多轮指代追问走知识检索必须使用 resolved_query"""
    seen_queries: list[str] = []

    async def fake_understand(q):
        seen_queries.append(q)
        return {"standard": q, "expanded": ["无理由退货"]}

    async def fake_search(q, **kw):
        return [{"id": 1, "question": "智能猫砂盆七天无理由", "answer": "未拆封支持7天无理由",
                 "rerank_score": 0.92, "section_path": "退换货", "content_type": "faq"}]

    async def fake_selfcheck(q, ev):
        return {"useful": True, "reason": "ok"}

    monkeypatch.setattr(nodes.query_understanding, "understand", fake_understand)
    monkeypatch.setattr(nodes.retrieval, "search_knowledge", fake_search)
    monkeypatch.setattr(nodes.selfcheck, "check_sufficient", fake_selfcheck)

    state = {
        "messages": [HumanMessage("它支持七天无理由吗")],
        "resolved_query": "智能猫砂盆支持七天无理由吗",
        "conversation_id": 10,
    }
    out = await nodes.retrieve_knowledge(state)
    assert seen_queries == ["智能猫砂盆支持七天无理由吗"]
    assert out["evidence_strong"] is True


@pytest.mark.asyncio
async def test_query_faq_low_confidence_records_to_pool(monkeypatch):
    """Scenario: 业务路调用 query_faq 证据不足时统一使用四信号置信度闸并落低置信池"""
    monkeypatch.setattr("app.config.settings.evidence_confidence_threshold", 0.5)

    async def fake_understand(q):
        return {"standard": q, "expanded": []}

    async def fake_search(*a, **kw):
        return [{"id": 1, "question": "无关问题", "answer": "无关答案",
                 "rerank_score": 0.12, "section_path": "s", "content_type": "faq"}]

    insert_mock = AsyncMock(return_value=1)
    monkeypatch.setattr(faq.query_understanding, "understand", fake_understand)
    monkeypatch.setattr(faq.retrieval, "search_knowledge", fake_search)
    monkeypatch.setattr(faq.repository, "insert_low_confidence", insert_mock)

    res = await faq.query_faq.ainvoke({"keyword": "宇宙飞船怎么保修", "conversation_id": 42})
    assert res["sufficient"] is False
    assert res["source"] == "retrieval_low_conf"
    assert insert_mock.await_count == 1
    args, kwargs = insert_mock.await_args
    assert args[0] == 42
    assert args[1] == "宇宙飞船怎么保修"
    assert args[2] == "retrieval_low_conf"
    assert kwargs["retrieved_chunks"]
