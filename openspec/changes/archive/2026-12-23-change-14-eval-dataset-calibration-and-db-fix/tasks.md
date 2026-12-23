# Tasks: change-14-eval-dataset-calibration-and-db-fix

- [x] 1. 修复 `evals/report.py` 中 `save_report_to_db` 导入 `app.db.base.async_session`。
- [x] 2. 更新 `evals/scorers.py`（中断轮次允许空 `answer`）与 `evals/runner.py`（在线模式默认跳过 `offline_only` 故障注入用例）。
- [x] 3. 对齐 `evals/adapters.py` 离线知识库与 `evals/datasets/` 中受影响的真实条款、订单状态与改写断言。
- [x] 4. 运行 `pytest`、离线 100 条全量与在线实测验证校准效果，归档并推送。
