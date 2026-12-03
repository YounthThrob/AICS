# Spec: refund-and-react

> 归档自 `2026-12-03-change-02-deterministic-refund-and-safe-react`

## Requirements

### Requirement: 确定性退款资格规则裁决
系统 SHALL 通过确定性规则引擎校验订单退款资格，禁止由 LLM 绕过规则直接放行退款表单或写入退款工单。

#### Scenario: 待付款订单尝试申请退款
- **GIVEN** 订单 `1001` 归属当前用户，状态为 `待付款`
- **WHEN** 用户发起退款申请（无论通过对话触发还是直接调用 `/api/actions/create-refund`）
- **THEN** 规则引擎 MUST 返回 `eligible=false, reason_code="UNPAID_CANCEL_ONLY"`，系统不得弹出退款表单或创建退款工单，并引导用户直接取消订单

#### Scenario: 签收超过 7 天申请无理由退款
- **GIVEN** 订单 `1002` 归属当前用户，状态为 `已签收`，`signed_at` 距今已超过 7 天
- **WHEN** 用户申请无理由退款
- **THEN** 规则引擎 MUST 返回 `eligible=false, reason_code="EXCEED_7_DAYS"`，Agent 向用户解释超期原因并提供人工咨询入口

#### Scenario: 用户语句包含年份数字与真实订单号
- **GIVEN** 用户拥有订单 `1001`，发送消息“我买的 2026 款猫砂盆，想退订单 1001”
- **WHEN** 系统提取订单号
- **THEN** 系统 MUST 提取出 `1001` 而非 `2026`，且不错误弹出订单选择器

### Requirement: ReAct 步数触顶安全收口
系统 SHALL 在 ReAct 循环达到 `max_agent_steps` 且模型仍产出 `tool_calls` 时，补齐未执行工具调用的配对响应消息并输出安全兜底回复，确保会话可继续多轮对话。

#### Scenario: ReAct 步数触顶后用户继续发起下一轮提问
- **GIVEN** `max_agent_steps=2`，第 2 步 `main_agent` 仍返回带 `tool_calls` 的 `AIMessage`
- **WHEN** 图进入 `agent_limit_fallback` 节点结束本轮，随后用户在同一 `conversation_id` 发送新一轮消息
- **THEN** Checkpointer 中每个 `tool_call_id` MUST 均有配对的 `ToolMessage` 且末尾为可读的 `AIMessage`；下一轮调用上游模型 MUST 正常成功且不触发协议 `400` 错误
