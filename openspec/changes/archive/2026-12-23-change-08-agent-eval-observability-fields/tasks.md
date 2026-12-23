# Tasks: change-08-agent-eval-observability-fields

- [x] 1. 在 `app/schemas/agent.py` 的 `AgentResponse` 新增可选观测字段（`intent`, `intents`, `route`, `tokens_used`, `trace`, `turn_tool_calls`, `turn_tool_results`）。
- [x] 2. 在 `app/api/agent.py` 实现本轮增量工具轨迹提取 `_turn_views_from_state` 并透传 `state` 中的观测字段。
- [x] 3. 在 `tests/test_agent_api.py` 新增观测字段透传与多轮增量工具轨迹隔离单元测试并运行通过。
