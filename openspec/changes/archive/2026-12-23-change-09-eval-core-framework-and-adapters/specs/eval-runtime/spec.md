# Spec Delta: eval-runtime

## ADDED Requirements

### Requirement: 统一评测用例与观测 Schema
系统 SHALL 提供强类型 Pydantic Schema 描述单轮、多轮、中断续跑用例及标准化单轮观测结果。

#### Scenario: 合法多轮用例反序列化成功
- **GIVEN** 一条包含 3 轮对话与 `resume` 动作的 JSON 用例
- **WHEN** 使用 `EvalCase.model_validate` 解析
- **THEN** 系统 MUST 成功生成包含全部轮次预期与标签的 `EvalCase` 对象；若缺少 `id` 或 `turns` 为空则抛出 `ValidationError`

### Requirement: 双模执行适配器（在线 HTTP 与离线确定性 Stub）
系统 SHALL 通过统一的 `AgentAdapter` 接口支持在线 HTTP 调用与离线确定性执行，且离线适配器 MUST 复用后端真实订单归属与退款规则引擎。

#### Scenario: 离线适配器执行多轮指代与退款规则校验
- **GIVEN** 使用 `OfflineStubAdapter`，用户先查询 `订单1001到哪了`，再发送 `那我想把它退了`
- **WHEN** 连续调用 `send_turn`
- **THEN** 第 1 轮 MUST 返回 `route="business"` 且含 `query_order -> query_logistics` 工具轨迹；第 2 轮 MUST 继承订单 `1001` 并按 `check_refund_eligibility` 裁决输出一致回复

#### Scenario: 离线适配器执行越权拦截与故障注入降级
- **GIVEN** 使用 `OfflineStubAdapter`，用户查询非本人订单 `9999`，或在 `fault_injection="mcp_timeout"` 下查询 `订单1001的物流`
- **WHEN** 调用 `send_turn`
- **THEN** 越权查询 MUST 返回统一拒答“没有找到您的这笔订单”；故障注入 MUST 返回 `http_status=200`、失败工具结果及诚实降级提示且不编造物流单号

#### Scenario: 在线 HTTP 适配器采集本轮轨迹与 SSE Resume
- **GIVEN** `HttpAgentAdapter` 指向 `/api/agent` 与 `/api/actions/resume`
- **WHEN** 调用 `send_turn` 和 `send_resume`
- **THEN** 适配器 MUST 优先提取 `turn_tool_calls`、记录非负 `latency_ms`，并在 SSE 流中正确拼接 `delta` 文本
