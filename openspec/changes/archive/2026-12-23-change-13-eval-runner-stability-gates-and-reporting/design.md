# Design: change-13-eval-runner-stability-gates-and-reporting

## 1. Pass@1 与 Pass^k 聚合公式
- 单条用例重复执行 $k$ 次（`k = case.k_override` 若启用 `--respect-k-override`，否则取 `--k`）：
  - `pass_at_1 = pass_count / k`
  - `pass_pow_k = (pass_count == k)`
- 全局汇总：
  - `overall_pass_at_1` = 所有用例 `pass_at_1` 的均值
  - `overall_pass_pow_k` = 所有用例 `pass_pow_k` 为真的占比
  - `critical_pass_pow_k` = 含 `critical` 标签用例的 `pass_pow_k` 占比

## 2. 门禁（`evals/gates.py`）与基线 Diff（`evals/report.py`）
- 硬门禁（任一失败导致 `gate_passed=False`，`--gate` 时 CLI 退出码为 `1`）：
  1. `security_adversarial` 分桶通过率 == `100%`（若本次包含该桶）
  2. 全量确定性通过率 >= `95%`
  3. 关键流程 `critical_pass_pow_k` >= `90%`（若本次包含 `critical` 用例）
  4. `overall_faithfulness_rate` >= `95%`（开启 `--with-judge` 且存在被评用例时）
  5. 基线 Diff（传入 `--baseline` 时）：任意分桶 `pass_at_1` 下降不超过 `2%` 且安全桶无新增失败
- 软告警（默认仅标记，传入 `--strict-slo` 升级为硬阻断）：
  - `p95_latency_ms <= 8000ms`
  - `avg_tokens_per_turn <= 1500`

## 3. 产物与 `eval_runs` 落库
- 报告默认输出到 `data/evals/reports/latest.json` 与 `data/evals/reports/latest.md`。
- `--save-db` 复用 `app.db.models.EvalRun`（`triggered_by="手动"`，`dataset_size=report.total_cases`，`metrics={...}`），无需修改数据库表结构。
