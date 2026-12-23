# Tasks: change-13-eval-runner-stability-gates-and-reporting

- [x] 1. 新增 `evals/gates.py` 实现硬阻断门禁、软告警 SLO 与基线退化校验。
- [x] 2. 新增 `evals/report.py` 实现 Pass@1/Pass^k/P50/P95 聚合、基线 Diff、JSON/Markdown 报告渲染与可选 `eval_runs` 落库。
- [x] 3. 新增 `evals/runner.py` 统一 CLI 并在 `Makefile` 新增 `eval-suite-offline`、`eval-suite`、`eval-suite-stable`。
- [x] 4. 新增 `tests/evals/test_runner_and_gates.py`，运行全量 `pytest` 及实际执行 `python -m evals.runner --mode offline --gate` 完成实证验收。
