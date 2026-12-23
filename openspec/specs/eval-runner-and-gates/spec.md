# Spec Delta: eval-runner-and-gates

## ADDED Requirements

### Requirement: 统一评测 CLI 与 Pass^k 稳定性聚合
系统 SHALL 提供 `python -m evals.runner` 统一入口，支持离线/在线双模切换、分桶与标签过滤以及重复运行 `k` 次计算 Pass@1 与 Pass^k。

#### Scenario: 离线全量运行 100 条用例并生成报告
- **GIVEN** 7 大分桶 100 条黄金评测集就绪
- **WHEN** 执行 `python -m evals.runner --mode offline --gate`
- **THEN** 系统 MUST 输出 `latest.json` 与 `latest.md`，`total_cases == 100`，所有硬门禁通过并返回退出码 `0`

#### Scenario: Pass^k 捕获偶发不稳定用例
- **GIVEN** 某条用例在 `k=3` 次运行中通过 2 次、失败 1 次
- **WHEN** 聚合器计算稳定性指标
- **THEN** 该用例的 `pass_at_1` MUST 约为 `0.6667`，而 `pass_pow_k` MUST 为 `False`

### Requirement: 自动化门禁与基线 Diff 退化阻断
系统 SHALL 支持与历史基线 JSON 对比，并在安全对抗未达 100%、轨迹通过率低于阈值或分桶退化超限时返回非 0 退出码。

#### Scenario: 安全桶出现单条失败或基线分桶退化超过 2% 触发阻断
- **GIVEN** 当前评测结果中 `security_adversarial` 通过率为 90%，或某分桶较基线下降 5%
- **WHEN** 启用 `--gate` 运行门禁检查
- **THEN** `report.gate_passed` MUST 为 `False` 且 CLI 退出码 MUST 为 `1`
