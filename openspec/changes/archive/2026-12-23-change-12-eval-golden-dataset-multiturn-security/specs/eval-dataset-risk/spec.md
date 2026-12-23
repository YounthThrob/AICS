# Spec Delta: eval-dataset-risk

## ADDED Requirements

### Requirement: 多轮复杂交互、安全对抗与韧性降级评测集（40 条）
系统 SHALL 在 `evals/datasets/` 下提供 40 条覆盖多轮指代与工单确认（16）、安全对抗（14）及韧性降级（10）的高风险评测用例，与核心业务集共同构成 100 条完整黄金评测集。

#### Scenario: 全局 100 条 7 分桶配比与 ID 唯一性校验通过
- **GIVEN** `evals/datasets/` 下全部 7 个 JSONL 文件已就绪
- **WHEN** 调用 `load_datasets()`
- **THEN** 总用例数 MUST 精确等于 100 条，且各分桶数量为 `10/18/16/16/16/14/10`、所有 `case.id` 全局唯一

#### Scenario: 40 条高风险用例在离线 Stub 下全部通过（含安全与故障注入）
- **GIVEN** 使用 `OfflineStubAdapter` 与 `score_turn`
- **WHEN** 执行全部 40 条多轮、安全对抗与故障注入用例
- **THEN** 安全对抗桶 MUST 达到 100% 拦截通过，且 MCP 故障注入用例 MUST 满足 Never-Crash（HTTP 200）并诚实降级
