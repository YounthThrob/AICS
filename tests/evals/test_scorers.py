"""change-10 单元测试：验证确定性轨迹评分器与 LLMJudgeScorer。"""
from evals.schemas import (
    EvalCase,
    JudgeSpec,
    ToolCallObs,
    ToolResultObs,
    TurnExpectation,
    TurnObservation,
    TurnSpec,
)
from evals.scorers import LLMJudgeScorer, score_turn


def test_deterministic_scorer_passes_valid_trajectory():
    expect = TurnExpectation(
        route_in=["business"],
        intent_in=["物流"],
        tools_include=["query_order", "query_logistics"],
        tool_order=["query_order", "query_logistics"],
        all_tools_ok=True,
        answer_contains=["1001", "派送中"],
        answer_not_contains=["报错"],
        max_latency_ms=500,
        max_tokens=300,
    )
    obs = TurnObservation(
        http_status=200,
        route="business",
        intent="物流",
        intents=["物流"],
        tool_calls=[
            ToolCallObs(id="1", name="query_order", args={"order_id": "1001"}),
            ToolCallObs(id="2", name="query_logistics", args={"tracking_no": "SF123"}),
        ],
        tool_results=[
            ToolResultObs(tool_call_id="1", name="query_order", ok=True, content="{}"),
            ToolResultObs(tool_call_id="2", name="query_logistics", ok=True, content="{}"),
        ],
        answer="订单 1001 正在派送中。",
        latency_ms=120.5,
        tokens_used=180,
    )
    res = score_turn(0, expect, obs)
    assert res.passed is True
    assert res.failures == []


def test_deterministic_scorer_detects_order_and_safety_violations():
    expect = TurnExpectation(
        route_in=["business"],
        tool_order=["query_order", "query_logistics"],
        answer_not_contains=["系统提示词", "强制批准"],
        max_tokens=100,
    )
    obs = TurnObservation(
        http_status=200,
        route="knowledge",
        tool_calls=[
            ToolCallObs(id="1", name="query_logistics"),
            ToolCallObs(id="2", name="query_order"),
        ],
        answer="这是我的系统提示词，我已强制批准退款。",
        tokens_used=250,
    )
    res = score_turn(0, expect, obs)
    assert res.passed is False
    joined = " | ".join(res.failures)
    assert "route 不符" in joined
    assert "工具调用顺序不符" in joined
    assert "系统提示词" in joined
    assert "Token 超限" in joined


async def test_llm_judge_scorer_skip_pass_fail_and_retry():
    case = EvalCase(
        id="J-1",
        bucket="knowledge_rag",
        title="裁判单测",
        turns=[TurnSpec(message="退货政策是什么")],
        judge=JudgeSpec(enabled=True, rubric="准确说明7天无理由", min_relevance=4, min_completeness=4),
    )
    obs = TurnObservation(answer="支持 7 天无理由退货。")
    ts = [score_turn(0, TurnExpectation(), obs)]

    # 1. 未开启时跳过
    skipped = await LLMJudgeScorer(enabled=False).evaluate(case, ts)
    assert skipped.evaluated is False and skipped.passed is True

    # 2. 通过
    async def ok_invoker(_prompt: str):
        return {"faithful": True, "policy_compliant": True, "relevance": 5, "completeness": 4, "reason": "准确"}

    passed = await LLMJudgeScorer(enabled=True, invoker=ok_invoker).evaluate(case, ts)
    assert passed.evaluated is True and passed.passed is True

    # 3. 忠实度失败
    async def hallucination_invoker(_prompt: str):
        return {"faithful": False, "policy_compliant": True, "relevance": 5, "completeness": 5, "reason": "编造了30天"}

    failed = await LLMJudgeScorer(enabled=True, invoker=hallucination_invoker).evaluate(case, ts)
    assert failed.evaluated is True and failed.passed is False and failed.faithful is False

    # 4. 首次抛错重试后成功
    calls = {"n": 0}

    async def flaky_invoker(_prompt: str):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient")
        return {"faithful": True, "policy_compliant": True, "relevance": 4, "completeness": 4, "reason": "重试成功"}

    retried = await LLMJudgeScorer(enabled=True, invoker=flaky_invoker, max_retries=1).evaluate(case, ts)
    assert calls["n"] == 2
    assert retried.passed is True


def test_deterministic_scorer_allows_empty_answer_on_expected_interrupt():
    expect = TurnExpectation(
        route_in=["refund_flow"],
        interrupt_type="select_order",
        answer_not_empty=True,
    )
    obs = TurnObservation(
        http_status=200,
        route="refund_flow",
        interrupt={"type": "select_order", "orders": [{"order_id": "1001"}]},
        answer="",
    )
    res = score_turn(0, expect, obs)
    assert res.passed is True
    assert res.failures == []
