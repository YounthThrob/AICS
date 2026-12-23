# Design: change-08-agent-eval-observability-fields

## 1. 接口契约（向后兼容）

在 `app/schemas/agent.py` 的 `AgentResponse` 上追加带默认值的观测字段：

```python
class AgentResponse(BaseModel):
    conversation_id: int
    answer: str
    tool_calls: list[ToolCallView]
    tool_results: list[ToolResultView]
    turn_tool_calls: list[ToolCallView] = Field(default_factory=list)
    turn_tool_results: list[ToolResultView] = Field(default_factory=list)
    suggested_actions: list = Field(default_factory=list)
    interrupt: dict | None = Field(default=None)
    intent: str = ""
    intents: list[str] = Field(default_factory=list)
    route: str = ""
    tokens_used: int = 0
    trace: dict = Field(default_factory=dict)
```

## 2. 本轮增量工具轨迹截取逻辑

- 保留原有 `_views_from_state(state)` 给 `tool_calls` / `tool_results`，确保已有调用方和单测行为零变化。
- 新增 `_turn_views_from_state(state)`：从 `state["messages"]` 反向定位最后一条 `HumanMessage` 的下标 `idx`，仅对 `messages[idx + 1:]` 提取 `AIMessage.tool_calls` 和 `ToolMessage`，写入 `turn_tool_calls` 与 `turn_tool_results`。
- 若消息列表中无 `HumanMessage`（极端测试桩场景），退化为与全量消息一致。

## 3. 安全与防御性边界
- `trace`、`intents` 等字段缺失或为 `None` 时安全兜底为 `{}` / `[]` / `""` / `0`。
- 不暴露内部异常堆栈或敏感鉴权信息。
