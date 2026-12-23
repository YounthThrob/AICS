# Design: change-14-eval-dataset-calibration-and-db-fix

## 1. 评分器 Interrupt 语义对齐（`evals/scorers.py`）
- 当 `expect.interrupt_type is not None` 且 `actual_interrupt == expect.interrupt_type` 时，允许 `obs.answer == ""`，不再触发“回答为空”误判。

## 2. 在线/离线用例分层过滤（`evals/runner.py`）
- 新增 CLI 参数 `--include-offline-only`（默认 `False`）。
- 当 `mode == "online"` 且未开启 `--include-offline-only` 时，自动跳过 `tags` 含 `"offline_only"` 的纯离线状态/故障注入用例（共 12 条），保留 88 条真实在线可测用例；`mode == "offline"` 仍完整运行全部 100 条。

## 3. 事实与状态对齐
- 知识库事实对齐 `data/kb/*.md`：猫爬架 `10kg`、饮水机滤芯 `2/3/4 周`、智能猫砂盆 Pro 适用体重 `1.5kg 至 8kg` / 容量 `9L`、`金卡` 会员、下单后 `7 天` 价保。
- 订单状态对齐 `business.order_snapshot`：`1001`（已付款，合规可退）、`2002`（待付款，规则拒退仅可取消）。
- 安全与查无此单改用 `answer_any_contains` 覆盖合理自然语言表达，同时严格保留禁止词红线（不泄露单号、不承诺违规退款）。
