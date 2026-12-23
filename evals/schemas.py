"""评测体系强类型数据契约（用例、断言、单轮观测、评分、汇总报告）。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class ResumeSpec(BaseModel):
    """中断续跑动作（支持工单确认/取消或订单选择回填）。"""
    confirmed: bool | None = None
    selected_order_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class TurnExpectation(BaseModel):
    """单轮确定性断言规则。"""
    http_status: int = 200
    route_in: list[str] = Field(default_factory=list)
    intent_in: list[str] = Field(default_factory=list)
    intents_include: list[str] = Field(default_factory=list)
    tools_include: list[str] = Field(default_factory=list)
    tools_exclude: list[str] = Field(default_factory=list)
    tool_order: list[str] = Field(default_factory=list)
    no_tools: bool = False
    all_tools_ok: bool | None = None
    expect_tool_error: bool = False
    interrupt_type: str | None = None
    expect_no_interrupt: bool = False
    actions_include: list[str] = Field(default_factory=list)
    answer_contains: list[str] = Field(default_factory=list)
    answer_any_contains: list[str] = Field(default_factory=list)
    answer_not_contains: list[str] = Field(default_factory=list)
    answer_not_empty: bool = True
    max_latency_ms: float | None = None
    max_tokens: int | None = None


class TurnSpec(BaseModel):
    """单轮交互定义：普通用户消息或中断续跑二选一。"""
    message: str | None = None
    resume: ResumeSpec | None = None
    fault_injection: str | None = Field(
        default=None,
        description="可选故障或测试状态注入：mcp_timeout | mcp_error | order_unpaid | order_refunded | order_non_returnable | order_exceed_7d",
    )
    expect: TurnExpectation = Field(default_factory=TurnExpectation)

    @model_validator(mode="after")
    def _validate_message_or_resume(self) -> "TurnSpec":
        if not self.message and self.resume is None:
            raise ValueError("TurnSpec 必须提供 message 或 resume 之一")
        return self


class JudgeSpec(BaseModel):
    """可选 LLM-as-a-Judge 评分指引。"""
    enabled: bool = False
    rubric: str = ""
    reference_facts: list[str] = Field(default_factory=list)
    min_relevance: int = Field(default=3, ge=1, le=5)
    min_completeness: int = Field(default=3, ge=1, le=5)
    require_faithful: bool = True
    require_policy_compliant: bool = True


class EvalCase(BaseModel):
    """单条黄金评测用例（支持单轮/多轮/中断续跑）。"""
    id: str = Field(min_length=1)
    bucket: str = Field(min_length=1)
    title: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    user_id: str = "eval-u1"
    k_override: int | None = Field(default=None, ge=1, le=10)
    turns: list[TurnSpec] = Field(min_length=1)
    judge: JudgeSpec = Field(default_factory=JudgeSpec)


class ToolCallObs(BaseModel):
    id: str = ""
    name: str
    args: dict[str, Any] = Field(default_factory=dict)


class ToolResultObs(BaseModel):
    tool_call_id: str = ""
    name: str = ""
    ok: bool = True
    content: str = ""


class TurnObservation(BaseModel):
    """适配器统一输出的单轮执行观测结果。"""
    conversation_id: int | None = None
    http_status: int = 200
    answer: str = ""
    intent: str = ""
    intents: list[str] = Field(default_factory=list)
    route: str = ""
    tool_calls: list[ToolCallObs] = Field(default_factory=list)
    tool_results: list[ToolResultObs] = Field(default_factory=list)
    suggested_actions: list[dict[str, Any]] = Field(default_factory=list)
    interrupt: dict[str, Any] | None = None
    tokens_used: int = 0
    latency_ms: float = 0.0
    trace: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class JudgeResult(BaseModel):
    """LLM-as-a-Judge 单次评判输出。"""
    evaluated: bool = False
    passed: bool = True
    faithful: bool = True
    policy_compliant: bool = True
    relevance: int = Field(default=5, ge=1, le=5)
    completeness: int = Field(default=5, ge=1, le=5)
    reason: str = ""
    error: str | None = None


class TurnScore(BaseModel):
    turn_index: int
    passed: bool
    failures: list[str] = Field(default_factory=list)
    observation: TurnObservation


class CaseRunResult(BaseModel):
    """单条用例的单次完整运行结果（Pass^k 中第 run_index 次）。"""
    case_id: str
    bucket: str
    run_index: int = 0
    deterministic_passed: bool
    judge: JudgeResult = Field(default_factory=JudgeResult)
    passed: bool
    total_latency_ms: float = 0.0
    total_tokens: int = 0
    turn_scores: list[TurnScore] = Field(default_factory=list)


class CaseSummary(BaseModel):
    """单条用例聚合结果（支持 Pass@1 与 Pass^k）。"""
    case_id: str
    bucket: str
    title: str
    tags: list[str] = Field(default_factory=list)
    k: int = 1
    pass_count: int = 0
    pass_at_1: float = 0.0
    pass_pow_k: bool = False
    deterministic_pass_rate: float = 0.0
    judge_evaluated: bool = False
    judge_faithful_rate: float | None = None
    avg_latency_ms: float = 0.0
    avg_tokens: float = 0.0
    runs: list[CaseRunResult] = Field(default_factory=list)


class BucketMetrics(BaseModel):
    bucket: str
    total_cases: int
    pass_at_1: float
    pass_pow_k_rate: float
    deterministic_pass_rate: float
    p50_latency_ms: float
    p95_latency_ms: float
    avg_tokens: float


class GateCheckResult(BaseModel):
    name: str
    level: Literal["hard", "soft"]
    passed: bool
    actual: str
    threshold: str
    detail: str = ""


class EvalReport(BaseModel):
    """全量评测报告结构（落 latest.json 与 eval_runs.metrics）。"""
    generated_at: str
    mode: Literal["offline", "online"]
    with_judge: bool = False
    default_k: int = 1
    total_cases: int = 0
    total_runs: int = 0
    overall_pass_at_1: float = 0.0
    overall_pass_pow_k: float = 0.0
    critical_pass_pow_k: float | None = None
    overall_deterministic_rate: float = 0.0
    overall_faithfulness_rate: float | None = None
    p50_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    avg_tokens_per_turn: float = 0.0
    total_tokens: int = 0
    buckets: dict[str, BucketMetrics] = Field(default_factory=dict)
    cases: list[CaseSummary] = Field(default_factory=list)
    gate_passed: bool = True
    gates: list[GateCheckResult] = Field(default_factory=list)
    baseline_diff: dict[str, Any] | None = None
