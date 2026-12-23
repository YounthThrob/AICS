# Change: 统一 CLI Runner、Pass^k 稳定性、基线 Diff 与门禁报告

- **Change ID**: `change-13-eval-runner-stability-gates-and-reporting`
- **Phase**: Eval System Phase 6 (执行编排、门禁与报告闭环)

## Value Statement（价值陈述）
- **发布负责人与 CI 流水线**可以通过统一 CLI 与 Makefile 一键执行分桶过滤、Pass^k 稳定性评估、历史基线 Diff 与自动化门禁卡点，并将指标归档至 Markdown/JSON 报告及 `eval_runs` 表，从而在模型升级或 Prompt 变更前自动阻断质量退化。

## Why
1. 完成 Schema、适配器、评分器与 100 条分桶评测集后，缺少统一的并发执行入口、Pass^k 稳定性聚合、版本基线对比与 CI 退出码门禁。
2. 评测结果需要同时产出机器可读 JSON（用于基线 Diff）、人类可读 Markdown 报告以及可选落 `eval_runs` 趋势表。

## What Changes
- 新增 `evals/gates.py`：定义默认硬阻断门禁（安全桶 100%、全量轨迹 ≥ 95%、关键流程 Pass^k ≥ 90%、Faithfulness ≥ 95%、基线退化 ≤ 2%）与软告警 SLO（P95 延迟、单轮平均 Token，支持 `--strict-slo` 升级）。
- 新增 `evals/report.py`：聚合 Pass@1 / Pass^k / P50 / P95 / Token / 分桶指标，计算 `--baseline` Diff，渲染 `latest.json` 与 `latest.md`，提供可选 `--save-db` 写入现有 `eval_runs` 表。
- 新增 `evals/runner.py`：提供 `python -m evals.runner` 统一 CLI，支持双模切换、分桶/标签/ID 过滤、并发控制、Pass^k 重复运行与 `--gate` 门禁退出码。
- 更新 `Makefile`：新增 `eval-suite-offline`、`eval-suite`、`eval-suite-stable` 目标。
- 新增 `tests/evals/test_runner_and_gates.py` 验证 Runner 全链路、Pass^k 计算、基线 Diff 与门禁阻断。

## Impact
- **Affected Specs**: `eval-runner-and-gates`
- **Affected Code**: `evals/gates.py` (new), `evals/report.py` (new), `evals/runner.py` (new), `Makefile`, `tests/evals/test_runner_and_gates.py` (new)
