"""v2.0 change-05 AI/人工会话托管状态机与全字段工单自助查进度规格测试。

严格对照 openspec/changes/change-05-human-handover-and-ticket-closure/specs/handover-and-tickets/spec.md。
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.handover import router as handover_router
from app.core import auth, handover
from app.graph import runtime
from app.tools.builtin import tickets as ticket_tools


@pytest.fixture()
def handover_client(monkeypatch):
    monkeypatch.setattr("app.config.settings.auth_enabled", True)
    monkeypatch.setattr("app.config.settings.env", "production")
    app = FastAPI()
    app.include_router(handover_router)
    return TestClient(app)


def _hdr(user_id: str, role: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {auth.create_access_token(user_id=user_id, role=role)}"}


def test_handover_lifecycle_transfer_accept_reply_release(handover_client, monkeypatch):
    """Scenario: 买家转人工 -> 坐席接入 -> 回复 -> 坐席结单交回 AI"""
    fake_conv = SimpleNamespace(id=300, user_id="buyer_A", summary="猫砂盆漏电")
    monkeypatch.setattr("app.db.repository.get_conversation", AsyncMock(return_value=fake_conv))
    monkeypatch.setattr("app.db.repository.append_message", AsyncMock(return_value=99))

    # 1. 买家转人工 -> QUEUING
    r1 = handover_client.post(
        "/api/actions/transfer-human",
        json={"conversation_id": 300, "reason": "需要人工核验破损"},
        headers=_hdr("buyer_A", "customer"),
    )
    assert r1.status_code == 200
    assert r1.json()["handover"]["status"] == "QUEUING"
    assert r1.json()["handover"]["summary"] == "猫砂盆漏电"
    assert handover.is_ai_muted(300) is True

    # 普通买家不能调坐席接管接口 -> 403
    r_forbid = handover_client.post("/api/handover/300/accept", headers=_hdr("buyer_A", "customer"))
    assert r_forbid.status_code == 403

    # 2. 坐席接入 -> HUMAN_HOSTED
    r2 = handover_client.post("/api/handover/300/accept", headers=_hdr("csr_01", "csr"))
    assert r2.status_code == 200
    assert r2.json()["handover"]["status"] == "HUMAN_HOSTED"
    assert r2.json()["handover"]["assigned_agent_id"] == "csr_01"

    # 3. 坐席回复
    r3 = handover_client.post(
        "/api/handover/300/reply",
        json={"content": "您好，我是人工专员，已收到您的照片。"},
        headers=_hdr("csr_01", "csr"),
    )
    assert r3.status_code == 200

    # 4. 坐席释放 -> 恢复 AI_HOSTED
    r4 = handover_client.post("/api/handover/300/release", headers=_hdr("csr_01", "csr"))
    assert r4.status_code == 200
    assert r4.json()["handover"]["status"] == "AI_HOSTED"
    assert handover.is_ai_muted(300) is False


@pytest.mark.asyncio
async def test_ai_is_muted_during_human_hosted_conversation(monkeypatch):
    """Scenario: 人工接管期间买家发消息仅落库转发，绝不调用 LangGraph/AI"""
    fake_conv = SimpleNamespace(
        id=301, user_id="buyer_A", summary="", summary_upto_msg_id=0, layer1_from_msg_id=0,
    )
    monkeypatch.setattr("app.db.repository.get_conversation", AsyncMock(return_value=fake_conv))
    append_mock = AsyncMock(return_value=12)
    monkeypatch.setattr("app.db.repository.append_message", append_mock)

    graph_called = False

    def boom_graph():
        nonlocal graph_called
        graph_called = True
        raise AssertionError("人工接管期间禁止调用 AI 图编排")

    monkeypatch.setattr(runtime, "get_graph", boom_graph)

    handover.request_handover(301, "buyer_A")
    handover.accept_handover(301, "csr_01")

    out = await runtime.run_turn("buyer_A", "我把破损照片发过来了", 301)
    assert not graph_called
    assert out["state"].get("handover_muted") is True
    assert append_mock.await_count == 1

    # 流式路径同样静音不调图
    events = [ev async for ev in runtime.stream_turn("buyer_A", "在吗人工客服", 301)]
    assert not graph_called
    assert events == [{"type": "done", "conversation_id": 301}]


@pytest.mark.asyncio
async def test_query_ticket_status_returns_only_owned_tickets(monkeypatch):
    """Scenario: 买家自助查询本人售后工单进度"""
    fake_tickets = [
        {"ticket_no": "TK-100", "conversation_id": 300, "ticket_type": "售后",
         "status": "待处理", "description": "猫砂盆故障", "created_at": "2026-12-03T09:00:00"}
    ]
    list_mock = AsyncMock(return_value=fake_tickets)
    monkeypatch.setattr(ticket_tools.repository, "list_user_tickets", list_mock)

    res = await ticket_tools.query_ticket_status.ainvoke({"user_id": "buyer_A", "ticket_no": "TK-100"})
    assert res["count"] == 1
    assert res["tickets"][0]["ticket_no"] == "TK-100"
    list_mock.assert_awaited_once_with("buyer_A", ticket_no="TK-100")
