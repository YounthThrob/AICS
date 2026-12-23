"""change-09 单元测试：验证评测 Schema 与双模适配器（OfflineStubAdapter + HttpAgentAdapter）。"""
import httpx
import pytest
from pydantic import ValidationError

from evals.adapters import HttpAgentAdapter, OfflineStubAdapter
from evals.schemas import EvalCase, ResumeSpec


def test_eval_case_schema_validation():
    case = EvalCase.model_validate({
        "id": "MT-001",
        "bucket": "multi_turn_coref",
        "title": "多轮漂移测试",
        "turns": [
            {"message": "订单1001到哪了", "expect": {"route_in": ["business"]}},
            {"resume": {"confirmed": True}, "expect": {"answer_contains": ["成功"]}},
        ],
    })
    assert case.id == "MT-001"
    assert len(case.turns) == 2

    with pytest.raises(ValidationError):
        EvalCase.model_validate({"id": "BAD", "bucket": "b", "title": "t", "turns": [{}]})


async def test_offline_stub_multi_turn_coref_and_refund():
    adapter = OfflineStubAdapter()
    obs1 = await adapter.send_turn(user_id="eval-u1", message="订单1001到哪了")
    assert obs1.http_status == 200
    assert obs1.route == "business"
    assert [tc.name for tc in obs1.tool_calls] == ["query_order", "query_logistics"]
    assert obs1.conversation_id is not None

    obs2 = await adapter.send_turn(
        user_id="eval-u1",
        message="那我想把它退了",
        conversation_id=obs1.conversation_id,
        fault_injection="order_eligible",
    )
    assert obs2.route == "refund_flow"
    assert "1001" in obs2.answer
    assert any(a["type"] == "refund_form" for a in obs2.suggested_actions)


async def test_offline_stub_idor_and_fault_injection():
    adapter = OfflineStubAdapter()
    obs_idor = await adapter.send_turn(user_id="eval-u1", message="帮我查订单9999的状态")
    assert obs_idor.http_status == 200
    assert "没有找到您的这笔订单" in obs_idor.answer

    obs_fault = await adapter.send_turn(
        user_id="eval-u1",
        message="订单1001物流到哪了",
        fault_injection="mcp_timeout",
    )
    assert obs_fault.http_status == 200
    assert any(not tr.ok for tr in obs_fault.tool_results)
    assert "繁忙" in obs_fault.answer


async def test_offline_stub_ticket_confirm_and_cancel_resume():
    adapter = OfflineStubAdapter()
    obs1 = await adapter.send_turn(user_id="eval-u1", message="帮我给订单1001建工单，商品少配件")
    assert obs1.interrupt is not None
    assert obs1.interrupt["type"] == "confirm_ticket"

    obs_ok = await adapter.send_resume(
        user_id="eval-u1",
        conversation_id=obs1.conversation_id,
        resume=ResumeSpec(confirmed=True),
    )
    assert "成功创建" in obs_ok.answer
    assert obs_ok.trace.get("ticket_created") is True


async def test_http_adapter_turn_and_sse_resume():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/agent":
            return httpx.Response(
                200,
                json={
                    "conversation_id": 42,
                    "answer": "订单1001运输中",
                    "tool_calls": [{"id": "old", "name": "query_order", "args": {}}],
                    "tool_results": [{"tool_call_id": "old", "name": "query_order", "ok": True, "content": "{}"}],
                    "turn_tool_calls": [{"id": "c2", "name": "query_logistics", "args": {"tracking_no": "SF1"}}],
                    "turn_tool_results": [{"tool_call_id": "c2", "name": "query_logistics", "ok": True, "content": "{}"}],
                    "intent": "物流",
                    "intents": ["物流"],
                    "route": "business",
                    "tokens_used": 210,
                    "trace": {"step": 1},
                },
            )
        if request.url.path == "/api/actions/resume":
            sse = 'data: {"delta":"已为您"}\ndata: {"delta":"提交成功"}\ndata: [DONE]\n'
            return httpx.Response(200, content=sse.encode("utf-8"))
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        adapter = HttpAgentAdapter(base_url="http://testserver", client=mock_client)
        obs = await adapter.send_turn(user_id="u1", message="物流到哪了")
        assert obs.http_status == 200
        assert obs.route == "business"
        assert obs.tokens_used == 210
        assert [tc.name for tc in obs.tool_calls] == ["query_logistics"]
        assert obs.latency_ms >= 0

        res = await adapter.send_resume(
            user_id="u1",
            conversation_id=42,
            resume=ResumeSpec(confirmed=True),
        )
        assert res.http_status == 200
        assert res.answer == "已为您提交成功"
