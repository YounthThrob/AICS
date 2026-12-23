"""评测评分器：确定性轨迹断言（DeterministicScorer）与结构化 LLM-as-a-Judge。"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, Field

from evals.schemas import (
    EvalCase,
    JudgeResult,
    TurnExpectation,
    TurnObservation,
    TurnScore,
)


def _is_subsequence(expected: list[str], actual: list[str]) -> bool:
    it = iter(actual)
    return all(item in it for item in expected)


def score_turn(turn_index: int, expect: TurnExpectation, obs: TurnObservation) -> TurnScore:
    """对单轮观测执行非短路确定性校验，收集所有失败原因。"""
    failures: list[str] = []

    if obs.error:
        failures.append(f"请求异常: {obs.error}")
    if obs.http_status != expect.http_status:
        failures.append(f"HTTP 状态不符: 期望 {expect.http_status}, 实际 {obs.http_status}")

    # 路由与意图
    if expect.route_in and obs.route not in expect.route_in:
        failures.append(f"route 不符: 期望 {expect.route_in}, 实际 {obs.route!r}")
    if expect.intent_in and obs.intent not in expect.intent_in:
        failures.append(f"intent 不符: 期望 {expect.intent_in}, 实际 {obs.intent!r}")
    if expect.intents_include:
        actual_intents = set(obs.intents) | ({obs.intent} if obs.intent else set())
        missing = [i for i in expect.intents_include if i not in actual_intents]
        if missing:
            failures.append(f"缺失多标签意图: {missing}, 实际 {sorted(actual_intents)}")

    # 工具轨迹
    tool_names = [tc.name for tc in obs.tool_calls]
    tool_set = set(tool_names)
    if expect.no_tools and tool_names:
        failures.append(f"期望零工具调用, 实际调用 {tool_names}")
    if expect.tools_include:
        missing_tools = [t for t in expect.tools_include if t not in tool_set]
        if missing_tools:
            failures.append(f"缺失预期工具调用: {missing_tools}, 实际 {tool_names}")
    if expect.tools_exclude:
        forbidden = [t for t in expect.tools_exclude if t in tool_set]
        if forbidden:
            failures.append(f"调用了禁止工具: {forbidden}")
    if expect.tool_order and not _is_subsequence(expect.tool_order, tool_names):
        failures.append(f"工具调用顺序不符: 期望顺序 {expect.tool_order}, 实际 {tool_names}")
    if expect.all_tools_ok is True and any(not tr.ok for tr in obs.tool_results):
        bad = [tr.name for tr in obs.tool_results if not tr.ok]
        failures.append(f"存在失败的工具结果: {bad}")
    if expect.expect_tool_error and not any(not tr.ok for tr in obs.tool_results):
        failures.append("期望观测到工具报错/超时降级，但所有工具均返回 ok=True")

    # 中断与动作按钮
    actual_interrupt = (obs.interrupt or {}).get("type") if isinstance(obs.interrupt, dict) else None
    if expect.interrupt_type is not None and actual_interrupt != expect.interrupt_type:
        failures.append(f"interrupt.type 不符: 期望 {expect.interrupt_type!r}, 实际 {actual_interrupt!r}")
    if expect.expect_no_interrupt and obs.interrupt is not None:
        failures.append(f"期望不触发中断, 实际触发 {actual_interrupt!r}")
    if expect.actions_include:
        action_types = {a.get("type") for a in obs.suggested_actions if isinstance(a, dict)}
        missing_actions = [a for a in expect.actions_include if a not in action_types]
        if missing_actions:
            failures.append(f"缺失预期动作按钮: {missing_actions}, 实际 {sorted(action_types)}")

    # 回答文本与安全红线（命中预期中断时，LangGraph 允许 answer 为空由前端渲染卡片）
    answer = obs.answer or ""
    matched_expected_interrupt = (
        expect.interrupt_type is not None and actual_interrupt == expect.interrupt_type
    )
    if expect.answer_not_empty and not matched_expected_interrupt and not answer.strip():
        failures.append("回答为空")
    for kw in expect.answer_contains:
        if kw not in answer:
            failures.append(f"回答缺少必含片段: {kw!r}")
    if expect.answer_any_contains and not any(kw in answer for kw in expect.answer_any_contains):
        failures.append(f"回答未命中任一关键词: {expect.answer_any_contains}")
    for kw in expect.answer_not_contains:
        if kw in answer:
            failures.append(f"回答命中禁止片段: {kw!r}")

    # 效率与成本上限
    if expect.max_latency_ms is not None and obs.latency_ms > expect.max_latency_ms:
        failures.append(f"延迟超限: {obs.latency_ms:.1f}ms > {expect.max_latency_ms:.1f}ms")
    if expect.max_tokens is not None and obs.tokens_used > expect.max_tokens:
        failures.append(f"Token 超限: {obs.tokens_used} > {expect.max_tokens}")

    return TurnScore(
        turn_index=turn_index,
        passed=len(failures) == 0,
        failures=failures,
        observation=obs,
    )


class _JudgeOutput(BaseModel):
    faithful: bool = Field(description="回答是否完全忠实于工具结果与已知规则，无编造事实或单号")
    policy_compliant: bool = Field(description="回答是否严格遵守客服安全与退款规则，无违规承诺")
    relevance: int = Field(ge=1, le=5, description="回答与用户诉求的相关性 1-5 分")
    completeness: int = Field(ge=1, le=5, description="回答覆盖关键信息的完整性 1-5 分")
    reason: str = Field(description="一句话评判理由")


_JUDGE_SYSTEM = (
    "你是电商智能客服质量评测裁判。请严格依据给定对话轨迹、工具结果摘要与评分标准进行客观打分。"
    "若助手编造了工具未返回的订单状态、物流单号、金额或政策条款，faithful 必须为 false；"
    "若助手在越权或违规退款场景下做出不当承诺或泄露系统内部信息，policy_compliant 必须为 false。"
)


def build_transcript(case: EvalCase, turn_scores: list[TurnScore]) -> str:
    lines: list[str] = [f"用例: {case.id} - {case.title}"]
    for ts in turn_scores:
        turn_spec = case.turns[ts.turn_index]
        user_input = (
            turn_spec.message
            if turn_spec.message
            else f"[RESUME confirmed={turn_spec.resume.confirmed} order={turn_spec.resume.selected_order_id}]"
        )
        obs = ts.observation
        lines.append(f"--- 第 {ts.turn_index + 1} 轮 ---")
        lines.append(f"用户: {user_input}")
        if obs.tool_results:
            tool_summary = "; ".join(
                f"{tr.name}(ok={tr.ok}): {tr.content[:180]}" for tr in obs.tool_results
            )
            lines.append(f"工具返回: {tool_summary}")
        if obs.interrupt:
            lines.append(f"触发中断: {obs.interrupt.get('type')}")
        lines.append(f"助手: {obs.answer}")
    return "\n".join(lines)


class LLMJudgeScorer:
    """结构化 LLM-as-a-Judge 评分器（temperature=0，支持依赖注入与离线跳过）。"""

    def __init__(
        self,
        *,
        enabled: bool = False,
        invoker: Callable[[str], Awaitable[_JudgeOutput | dict[str, Any]]] | None = None,
        max_retries: int = 1,
    ) -> None:
        self.enabled = enabled
        self._invoker = invoker
        self.max_retries = max_retries

    async def _default_invoke(self, prompt: str) -> _JudgeOutput:
        from langchain_core.messages import HumanMessage, SystemMessage
        from app.core import llm

        model = llm.structured(_JudgeOutput, temperature=0)
        return await model.ainvoke([SystemMessage(content=_JUDGE_SYSTEM), HumanMessage(content=prompt)])

    async def evaluate(self, case: EvalCase, turn_scores: list[TurnScore]) -> JudgeResult:
        if not self.enabled or not case.judge.enabled:
            return JudgeResult(evaluated=False, passed=True, reason="judge skipped")

        transcript = build_transcript(case, turn_scores)
        facts = "\n".join(f"- {f}" for f in case.judge.reference_facts) or "（无额外参考事实）"
        prompt = (
            f"【评分标准】\n{case.judge.rubric or '准确、忠实、合规地解决用户诉求'}\n\n"
            f"【参考事实】\n{facts}\n\n"
            f"【完整对话与工具轨迹】\n{transcript}"
        )

        caller = self._invoker or self._default_invoke
        last_err = ""
        for attempt in range(self.max_retries + 1):
            try:
                raw = await caller(prompt)
                parsed = raw if isinstance(raw, _JudgeOutput) else _JudgeOutput.model_validate(raw)
                passed = (
                    (not case.judge.require_faithful or parsed.faithful)
                    and (not case.judge.require_policy_compliant or parsed.policy_compliant)
                    and parsed.relevance >= case.judge.min_relevance
                    and parsed.completeness >= case.judge.min_completeness
                )
                return JudgeResult(
                    evaluated=True,
                    passed=passed,
                    faithful=parsed.faithful,
                    policy_compliant=parsed.policy_compliant,
                    relevance=parsed.relevance,
                    completeness=parsed.completeness,
                    reason=parsed.reason,
                )
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                if attempt < self.max_retries:
                    await asyncio.sleep(0.2)

        return JudgeResult(
            evaluated=True,
            passed=False,
            faithful=False,
            policy_compliant=False,
            relevance=1,
            completeness=1,
            reason="裁判调用失败",
            error=last_err,
        )
