# Change: Agent API 评测观测字段增强

- **Change ID**: `change-08-agent-eval-observability-fields`
- **Phase**: Eval System Phase 1 (评测可观测基础设施)

## Value Statement（价值陈述）
- **评测工程师**可以在调用 `POST /api/agent` 时直接获取本轮的路由、意图、Token 消耗与结构化 `trace`（含本轮增量工具轨迹），从而无需翻查应用日志即可对多轮对话执行精准的自动化轨迹断言。

## Why
1. 当前 `POST /api/agent` 的响应模型 `AgentResponse` 仅返回 `conversation_id`、`answer`、`tool_calls`、`tool_results`、`suggested_actions`、`interrupt`，缺少 `intent`、`intents`、`route`、`tokens_used` 和 `trace`。
2. 现有 `_views_from_state(state)` 扫描整个 `state["messages"]` 历史，多轮对话中第 N 轮返回会混入前序轮次的工具调用，导致自动化评测无法精确断言“本轮是否调用了某个工具”。

## What Changes
- 在 `app/schemas/agent.py` 的 `AgentResponse` 新增带默认值的可选观测字段：`intent`、`intents`、`route`、`tokens_used`、`trace`、`turn_tool_calls`、`turn_tool_results`（完全向后兼容现有字段与调用方）。
- 在 `app/api/agent.py` 中新增 `_current_turn_views_from_state(state)` 仅提取最后一条 `HumanMessage` 之后的本轮工具调用与结果，并从 `state` 透传上述观测字段。
- 不修改数据库表结构，不破坏现有单测与前端接口。

## Impact
- **Affected Specs**: `eval-observability`
- **Affected Code**: `app/schemas/agent.py`, `app/api/agent.py`, `tests/test_agent_api.py`
