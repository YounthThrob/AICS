"""v2.0 change-02 确定性退款规则引擎、精准订单号提取与 ReAct 触顶安全收口测试。

严格对照 openspec/changes/change-02-deterministic-refund-and-safe-react/specs/refund-and-react/spec.md。
"""
import datetime as dt

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.core import refund_rules
from app.graph import nodes
from app.graph.build import _builder
from app.graph.routing import should_continue


def test_refund_rules_unpaid_order_rejected():
    """Scenario: 待付款订单尝试申请退款 -> UNPAID_CANCEL_ONLY"""
    elig = refund_rules.check_refund_eligibility(
        "u1",
        "1001",
        order_data={"order_id": "1001", "status": "待付款", "amount": 299},
        skip_ownership=True,
    )
    assert elig.eligible is False
    assert elig.reason_code == "UNPAID_CANCEL_ONLY"
    assert elig.refundable_amount == 0


def test_refund_rules_exceed_7_days_rejected():
    """Scenario: 签收超过 7 天申请无理由退款 -> EXCEED_7_DAYS"""
    elig = refund_rules.check_refund_eligibility(
        "u1",
        "1002",
        order_data={
            "order_id": "1002",
            "status": "已签收",
            "amount": 599,
            "signed_at": "2026-07-01 12:00",
            "returnable": True,
            "refund_status": "NONE",
        },
        now=dt.datetime(2026, 7, 15, 12, 0),
        skip_ownership=True,
    )
    assert elig.eligible is False
    assert elig.reason_code == "EXCEED_7_DAYS"


def test_refund_rules_within_7_days_and_other_guards():
    """7 天内可退、已退款不可重复、不可退品类均按确定性规则判定"""
    ok = refund_rules.check_refund_eligibility(
        "u1",
        "1002",
        order_data={
            "order_id": "1002",
            "status": "已签收",
            "amount": 599,
            "signed_at": "2026-07-10 12:00",
            "returnable": True,
            "refund_status": "NONE",
        },
        now=dt.datetime(2026, 7, 15, 12, 0),
        skip_ownership=True,
    )
    assert ok.eligible is True
    assert ok.reason_code == "OK"
    assert ok.refundable_amount == 599

    dup = refund_rules.check_refund_eligibility(
        "u1",
        "1002",
        order_data={"order_id": "1002", "status": "已签收", "amount": 599, "refund_status": "AUDITING"},
        skip_ownership=True,
    )
    assert dup.eligible is False
    assert dup.reason_code == "ALREADY_REFUNDED"

    non_ret = refund_rules.check_refund_eligibility(
        "u1",
        "1002",
        order_data={"order_id": "1002", "status": "已付款", "amount": 599, "returnable": False},
        skip_ownership=True,
    )
    assert non_ret.eligible is False
    assert non_ret.reason_code == "NON_RETURNABLE_ITEM"


def test_extract_order_id_ignores_year_and_matches_user_orders():
    """Scenario: 用户语句包含年份数字与真实订单号 -> 提取 1001 而非 2026"""
    user_orders = [{"order_id": "1001"}, {"order_id": "2002"}]
    assert nodes._extract_order_id("我买的 2026 款猫砂盆，想退订单 1001", user_orders=user_orders) == "1001"
    # 即使没有传入 user_orders，也应跳过紧跟“款/年”的年份数字
    assert nodes._extract_order_id("我买的 2026 款猫砂盆，想退订单 8888") == "8888"


@pytest.mark.asyncio
async def test_agent_limit_fallback_pairs_tool_calls_and_preserves_session():
    """Scenario: ReAct 步数触顶时补齐 ToolMessage 并追加兜底 AIMessage，保证消息序列合法"""
    ai_with_calls = AIMessage(
        content="",
        tool_calls=[
            {"id": "call_1", "name": "query_order", "args": {"order_id": "1001"}},
            {"id": "call_2", "name": "query_logistics", "args": {"tracking_no": "SF123"}},
        ],
    )
    state = {
        "messages": [HumanMessage("查一下订单和物流"), ai_with_calls],
        "steps": 6,
        "suggested_actions": [],
    }
    assert should_continue(state) == "limit_reached"

    out = await nodes.agent_limit_fallback(state)
    added = out["messages"]
    tool_msgs = [m for m in added if isinstance(m, ToolMessage)]
    ai_msgs = [m for m in added if isinstance(m, AIMessage)]

    # 每个未执行 tool_call_id 都有配对 ToolMessage，末尾为可读 AIMessage
    assert {m.tool_call_id for m in tool_msgs} == {"call_1", "call_2"}
    assert len(ai_msgs) == 1 and ai_msgs[0].content == nodes.LIMIT_FALLBACK_REPLY
    assert out["answer"] == nodes.LIMIT_FALLBACK_REPLY
    assert any(a.get("type") == "transfer_human" for a in out["suggested_actions"])

    # 图拓扑包含 agent_limit_fallback 节点
    g = _builder().compile()
    assert "agent_limit_fallback" in set(g.get_graph().nodes)
