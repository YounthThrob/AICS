# Spec Delta: eval-calibration

## ADDED Requirements

### Requirement: 中断轮次空文本语义兼容
确定性评分器 SHALL 在预期中断类型与实际触发中断一致时，允许 `answer` 为空字符串。

#### Scenario: 触发 select_order 中断且 answer 为空判定通过
- **GIVEN** 预期 `interrupt_type="select_order"` 且 `answer_not_empty=True`
- **WHEN** 观测返回 `interrupt={"type": "select_order", "orders": [...]}` 且 `answer=""`
- **THEN** `score_turn` MUST 判定通过，不报“回答为空”

### Requirement: 在线模式自动区分离线故障注入用例
统一评测 Runner SHALL 在 `--mode online` 下默认跳过标记 `offline_only` 的故障注入用例，在 `--mode offline` 下全量执行全部 100 条用例。

#### Scenario: 在线模式过滤 offline_only 用例
- **GIVEN** 100 条黄金评测集中包含标记 `offline_only` 的纯离线故障注入用例
- **WHEN** 以 `--mode online` 运行且未传 `--include-offline-only`
- **THEN** Runner MUST 仅执行真实在线可测用例，避免因无法注入离线模拟故障产生假阴性
