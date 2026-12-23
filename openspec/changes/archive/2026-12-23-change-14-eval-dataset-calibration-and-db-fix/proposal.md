# Change: 评测集在线基线校准与 DB 落库修复

- **Change ID**: `change-14-eval-dataset-calibration-and-db-fix`
- **Phase**: Eval System Calibration (首次在线实测校准)

## Value Statement（价值陈述）
- **算法与测试工程师**可以使用与真实知识库条款、演示订单状态及 LangGraph 中断协议严格对齐的校准评测集（自动区分在线可测用例与离线故障注入用例），从而消除假阴性误报并精准暴露 Agent 的真实线上缺陷。

## Why
1. 首次全量 100 条在线实测（`eval_runs id=1`）暴露出多类假阴性误报：
   - 知识库事实偏差：`product-specs.md` 实际为猫爬架 `10kg`、饮水机滤芯 `2/3/4 周`、会员 `金卡/银卡`，原评测集写成了 `15kg` / `30 天` / `黑卡`。
   - 演示单真实状态偏差：`1001` 为已付款（可退），`2002` 为待付款（仅可取消），原退款用例误对 `2002` 期望 `refund_form`。
   - Interrupt 语义偏差：LangGraph 触发 `select_order` / `confirm_ticket` 中断时 `answer` 合法为空，原 `score_turn` 默认 `answer_not_empty=True` 导致误判。
   - 字面匹配过严与离线故障注入混跑：真实 LLM 会将“没有找到”自然改写为“没有查到”、将拒绝改写为“已拒绝该请求”；且带 `fault_injection` 的纯离线模拟用例在真实在线环境下无法触发模拟故障。
2. `evals/report.py` 中 `save_report_to_db` 误导入了 `AsyncSessionLocal`（实际为 `app.db.base.async_session`）。

## What Changes
- 修复 `evals/report.py` 中 `save_report_to_db` 的 `async_session` 导入。
- 更新 `evals/scorers.py`：当 `expect.interrupt_type` 命中实际中断时，跳过 `answer_not_empty` 强制校验。
- 更新 `evals/runner.py`：在线模式默认跳过标记 `offline_only` 的故障注入用例（可通过 `--include-offline-only` 强制包含），离线模式仍运行全量 100 条。
- 同步对齐 `evals/adapters.py` 离线知识库片段与 `evals/datasets/` 中受影响的事实、真实演示单状态与自然改写断言。

## Impact
- **Affected Specs**: `eval-calibration`
- **Affected Code**: `evals/report.py`, `evals/scorers.py`, `evals/runner.py`, `evals/adapters.py`, `evals/datasets/*.jsonl`, `tests/evals/`
