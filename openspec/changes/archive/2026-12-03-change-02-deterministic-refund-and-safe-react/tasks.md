# Tasks: change-02-deterministic-refund-and-safe-react

- [x] 1. 扩展 `app/tools/business.py` 订单快照字段，补齐 `signed_at`、`returnable`、`refund_status`（并预留真实中台 Adapter 接口）。
- [x] 2. 新增 `app/core/refund_rules.py` 实现 `check_refund_eligibility(user_id, order_id, now=...)` 确定性判定逻辑。
- [x] 3. 改造 `fetch_order`、`agent_tools`（`submit_refund` 拦截）与 `/api/actions/create-refund`，强制对接 `check_refund_eligibility`；更新 `REFUND_JUDGE_HINT` 使模型仅做解释与引导，不得推翻规则结论。
- [x] 4. 改进 `app/graph/nodes.py` 的 `_extract_order_id`，结合用户订单列表匹配并排除年份/型号数字误抓。
- [x] 5. 修改 `app/graph/routing.py` 与 `app/graph/build.py`，新增 `agent_limit_fallback` 收口节点处理 `steps >= max_agent_steps` 触顶场景。
- [x] 6. 编写单测与集成测试 `tests/test_refund_rules_and_react_limit.py`，覆盖所有规则分支与触顶后下一轮续聊场景。
