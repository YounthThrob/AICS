# Tasks: change-16-routing-precision-and-product-tool

- [x] 1. 在 `app/graph/routing.py` 收紧 `route_by_intent`：纯业务多标签直走 `business`，无知识诉求的退款多标签强制走 `refund_flow`。
- [x] 2. 在 `app/core/prompts.py` 优化 `TURN_ANALYSIS_SYSTEM`，明确克制多标规则及商品实时查价/库存归属业务工具。
- [x] 3. 在 `tests/test_multi_intent_routing.py` 补充新路由边界测试并运行 `pytest` 全部通过。
