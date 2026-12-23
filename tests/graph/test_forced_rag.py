# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
import pytest
from langchain_core.messages import HumanMessage

from app.graph import nodes


@pytest.mark.asyncio
async def test_forced_rag_strong_builds_evidence(monkeypatch):
    hits = [{"id": 1, "question": "退货政策", "answer": "7天无理由", "rerank_score": 0.9,
             "section_path": "政策/退货", "content_type": "policy"}]
    monkeypatch.setattr(nodes.query_understanding, "understand",
                        _aval({"standard": "退货政策", "expanded": []}))
    monkeypatch.setattr(nodes.retrieval, "search_knowledge", _aval(hits))
    monkeypatch.setattr(nodes.retrieval, "arrange_head_tail", lambda h: h)
    monkeypatch.setattr(nodes.selfcheck, "check_sufficient", _aval({"useful": True, "reason": ""}))

    out = await nodes.retrieve_knowledge({"messages": [HumanMessage("退货政策是什么")]})
    assert out["evidence_strong"] is True
    assert "[1]" in out["evidence"]
    assert out["citations"][0]["n"] == 1
    assert out["trace"]["forced_rag"] is True


@pytest.mark.asyncio
async def test_forced_rag_weak_when_below_threshold(monkeypatch):
    monkeypatch.setattr(nodes.query_understanding, "understand",
                        _aval({"standard": "注销账号", "expanded": []}))
    monkeypatch.setattr(nodes.retrieval, "search_knowledge", _aval([]))
    out = await nodes.retrieve_knowledge({"messages": [HumanMessage("怎么注销账号")]})
    assert out["evidence_strong"] is False
    assert out["trace"]["forced_rag"] is True


@pytest.mark.asyncio
async def test_classify_intent_sets_route_in_state(monkeypatch):
    # route 必须落进 State,否则 _agent_messages 判不出知识路、强制检索证据不会注入
    async def fake_classify(query, history=""):
        return {"intent": "退款退货", "confidence": 0.8}
    monkeypatch.setattr(nodes.intent_mod, "classify", fake_classify)
    out = await nodes.classify_intent({"messages": [HumanMessage("我要退货")]})
    assert out["intent"] == "退款退货"
    assert out["route"] == "refund_flow"      # ch06:退款退货 → refund_flow 出口
    assert out["trace"]["route"] == "refund_flow"


@pytest.mark.asyncio
async def test_confidence_check_traces_decision():
    assert (await nodes.confidence_check({"evidence_strong": True}))["trace"]["confidence"] == "strong"
    assert (await nodes.confidence_check({"evidence_strong": False}))["trace"]["confidence"] == "weak"


def _aval(value):
    async def _f(*a, **k):
        return value
    return _f


@pytest.mark.asyncio
async def test_retrieve_knowledge_fallback_keyword_recall(monkeypatch):
    """change-18: 首轮检索低分时，使用 expanded_keywords 执行二次回捞命中高分证据。"""
    from langchain_core.messages import HumanMessage
    from app.graph import nodes

    calls: list[str] = []

    async def fake_search(q, **kw):
        calls.append(q)
        if len(calls) == 1:
            return [{"id": 1, "question": "无关", "answer": "无关",
                     "rerank_score": 0.12, "section_path": "s", "content_type": "faq"}]
        return [{"id": 2, "question": "运费与包邮", "answer": "满 99 元包邮",
                 "rerank_score": 0.91, "section_path": "运费", "content_type": "faq"}]

    async def fake_selfcheck(q, ev):
        return {"useful": True, "reason": "ok"}

    monkeypatch.setattr(nodes.retrieval, "search_knowledge", fake_search)
    monkeypatch.setattr(nodes.selfcheck, "check_sufficient", fake_selfcheck)

    state = {
        "messages": [HumanMessage("请问商品包邮吗")],
        "resolved_query": "请问商品包邮吗",
        "expanded_keywords": ["包邮门槛", "运费标准"],
        "conversation_id": 20,
    }
    out = await nodes.retrieve_knowledge(state)
    assert len(calls) == 2
    assert out["evidence_strong"] is True
    assert "99" in out["evidence"]
