# Spec Delta: eval-observability

## ADDED Requirements

### Requirement: Agent API 评测观测字段透传
`POST /api/agent` 的响应 SHALL 在保持原有字段完全向后兼容的前提下，透传本轮状态机的 `intent`、`intents`、`route`、`tokens_used` 与 `trace`。

#### Scenario: 单轮对话返回完整观测字段
- **GIVEN** LangGraph 执行完本轮后 `state` 包含 `intent="物流"`、`intents=["物流"]`、`route="business"`、`tokens_used=320`、`trace={"analyze_turn": {"ms": 120}}`
- **WHEN** 客户端调用 `POST /api/agent`
- **THEN** 响应 JSON MUST 包含上述字段的准确值，且原有 `conversation_id`、`answer`、`tool_calls`、`tool_results`、`suggested_actions`、`interrupt` 字段保持不变

#### Scenario: state 缺失观测字段时安全回退默认值
- **GIVEN** 最小化桩或兜底分支返回的 `state` 不含 `intent`、`route`、`tokens_used`、`trace`
- **WHEN** 客户端调用 `POST /api/agent`
- **THEN** 响应 MUST 正常返回 HTTP `200`，且缺省字段分别回退为 `""`、`[]`、`0`、`{}`

### Requirement: 多轮对话本轮增量工具轨迹隔离
`POST /api/agent` SHALL 通过 `turn_tool_calls` 与 `turn_tool_results` 仅返回本轮（最后一条 `HumanMessage` 之后）的工具调用与结果，避免前序轮次历史串扰。

#### Scenario: 第二轮未调用工具时本轮轨迹为空
- **GIVEN** 会话第 1 轮调用了 `query_order`，第 2 轮用户输入“谢谢”走模板回复且未调用任何工具
- **WHEN** 第 2 轮调用 `POST /api/agent`
- **THEN** `turn_tool_calls` 与 `turn_tool_results` MUST 均为空列表 `[]`，而原有 `tool_calls` 仍保持历史兼容行为
