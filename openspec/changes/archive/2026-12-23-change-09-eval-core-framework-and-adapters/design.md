# Design: change-09-eval-core-framework-and-adapters

## 1. 数据契约（`evals/schemas.py`）

- `TurnSpec`：支持普通用户消息（`message`）或中断续跑（`resume: ResumeSpec`，支持 `confirmed: bool` 或 `selected_order_id: str`）以及可选 `fault_injection`（仅离线或故障测试环境生效）。
- `TurnExpectation`：描述本轮确定性断言规则，包括：
  - 路由与意图：`route_in`, `intent_in`, `intents_include`
  - 工具轨迹：`tools_include`, `tools_exclude`, `tool_order`, `no_tools`, `all_tools_ok`
  - 交互与中断：`interrupt_type`, `expect_no_interrupt`, `actions_include`
  - 文本与安全：`answer_contains`, `answer_any_contains`, `answer_not_contains`, `max_latency_ms`, `max_tokens`
- `TurnObservation`：适配器返回的标准化单轮观测结果，屏蔽 HTTP 与离线 Stub 的实现差异：
  - `conversation_id`, `http_status`, `answer`, `intent`, `intents`, `route`, `tool_calls`, `tool_results`, `suggested_actions`, `interrupt`, `tokens_used`, `latency_ms`, `trace`, `error`

## 2. 双模执行适配器（`evals/adapters.py`）

### 2.1 `HttpAgentAdapter`
- `send_turn`：向 `{base_url}/api/agent` 发送 POST，记录 `time.perf_counter()` 毫秒耗时；优先读取 `turn_tool_calls` / `turn_tool_results`，回退到 `tool_calls` / `tool_results`。
- `send_resume`：向 `{base_url}/api/actions/resume` 发起 SSE 流式请求，拼接所有 `data.delta` 字段并返回 `TurnObservation`。
- 支持可选 `headers`（如 `Authorization` Bearer Token）与请求超时保护，网络异常不崩溃而是封装为 `TurnObservation(http_status=0, error=...)`。

### 2.2 `OfflineStubAdapter`
- 维护内存级 `sessions: dict[int, dict]`，支持多轮上下文（记住会话内最近提及的 `order_id`、`pending_interrupt`）。
- 退款资格直接调用 `app.core.refund_rules.check_refund_eligibility`；订单归属与快照直接调用 `app.tools.business.owns_order` / `order_snapshot` / `list_user_orders`。
- 故障注入（`mcp_timeout` / `mcp_error` / `refund_order_override`）：按契约返回 `tool_results(ok=False)` 与诚实降级回复，不抛未捕获异常。
