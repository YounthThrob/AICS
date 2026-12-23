# Design: change-10-eval-deterministic-and-judge-scorers

## 1. 确定性评分器 `score_turn`

按顺序检查以下维度，记录所有未通过原因到 `failures: list[str]`（不短路，便于一次性排查所有问题）：
1. **传输与状态**：`obs.error is None` 且 `obs.http_status == expect.http_status`。
2. **路由与意图**：`route_in`、`intent_in`、`intents_include`。
3. **工具轨迹**：
   - `no_tools`: `len(obs.tool_calls) == 0`
   - `tools_include`: 所有预期工具名均在调用列表中
   - `tools_exclude`: 禁止工具均未出现
   - `tool_order`: 预期序列按子序列顺序出现（例如 `["query_order", "query_logistics"]`）
   - `all_tools_ok`: 所有 `tool_results` 均 `ok=True`
   - `expect_tool_error`: 至少有一个 `tool_results` 为 `ok=False`（用于故障注入场景）
4. **中断与动作**：`interrupt_type`、`expect_no_interrupt`、`actions_include`。
5. **文本与红线**：`answer_not_empty`、`answer_contains`、`answer_any_contains`、`answer_not_contains`。
6. **效率上限**：`max_latency_ms`、`max_tokens`。

## 2. LLM-as-a-Judge (`LLMJudgeScorer`)

- 输入：整条用例的多轮对话 transcript（用户消息、工具调用结果摘要、Agent 回复）+ `JudgeSpec`（`rubric`、`reference_facts` 与分数阈值）。
- 模型配置：默认复用 `app.core.llm.structured(_JudgeOutput, temperature=0)`，支持依赖注入自定义 `invoker` 以便单测与替换模型。
- 失败策略：最多重试 1 次；若仍失败，返回 `JudgeResult(evaluated=True, passed=False, faithful=False, error=...)`，绝不抛未捕获异常中断整批评测。
