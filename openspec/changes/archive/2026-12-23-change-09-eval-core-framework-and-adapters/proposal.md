# Change: 评测核心模型与双模执行适配器

- **Change ID**: `change-09-eval-core-framework-and-adapters`
- **Phase**: Eval System Phase 2 (评测协议与执行层)

## Value Statement（价值陈述）
- **研发与测试工程师**可以通过统一的数据 Schema 与双模执行适配器（在线 HTTP 与离线确定性 Stub）运行单轮、多轮及 Interrupt/Resume 评测用例，从而在无外部依赖的 CI 环境和真实服务环境下复用同一套执行协议。

## Why
1. 现有 `scripts/eval_ch05.py`、`eval_ch06.py`、`eval_ch08.py` 各自硬编码 `httpx` 请求与字典解析，强依赖全套在线服务，无法在离线/CI 环境验证评测逻辑。
2. 多轮对话、Interrupt/Resume（订单选择、工单确认/取消）与故障注入缺少统一的数据契约与执行抽象。

## What Changes
- 新增 `evals/schemas.py`：定义 `EvalCase`、`TurnSpec`、`ResumeSpec`、`TurnExpectation`、`JudgeSpec`、`TurnObservation`、`TurnScore`、`CaseRunResult`、`CaseSummary`、`EvalReport` 等强类型 Pydantic 模型。
- 新增 `evals/adapters.py`：定义异步抽象基类 `AgentAdapter`，实现：
  - `HttpAgentAdapter`：在线模式，调用 `POST /api/agent` 与 `POST /api/actions/resume`（解析 SSE `delta`），自动记录端到端 `latency_ms` 与本轮增量工具轨迹；
  - `OfflineStubAdapter`：离线确定性模式，复用 `app.tools.business` 与 `app.core.refund_rules` 真实规则引擎，维护多轮会话状态（指代订单号、待续跑中断），并支持 `fault_injection`（MCP 超时/报错、特殊订单状态覆盖）。
- 新增 `tests/evals/test_adapters.py` 验证 Schema 解析、离线/在线适配器行为与故障注入降级。

## Impact
- **Affected Specs**: `eval-runtime`
- **Affected Code**: `evals/__init__.py` (new), `evals/schemas.py` (new), `evals/adapters.py` (new), `tests/evals/test_adapters.py` (new)
