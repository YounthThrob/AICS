# Design: change-16-routing-precision-and-product-tool

## 1. 确定性路由收敛（`app/graph/routing.py`）
在 `route_by_intent(state)` 中处理 `len(intents) >= 2` 时：
- 提取 `non_complaint = [i for i in intents if i != "投诉"]`。
- 若 `non_complaint` 为空 → `"escalate"`。
- 若 `all(i in _BUSINESS_INTENTS for i in non_complaint)`（例如 `["订单", "物流"]`、`["订单", "保修维修"]`、`["订单", "人工"]`、`["投诉", "订单", "物流"]`）→ 直接走 `"business"`，不经过无知识的 `hybrid_prefetch`。
- 若 `"退款申请"` 或 `"退款退货"` 在 `non_complaint` 中且 `"商品咨询"` 不在其中 → 强制走 `"refund_flow"`，确保确定性退款状态机与规则校验不被绕过。
- 若 `len(non_complaint) == 1 and non_complaint[0] == "商品咨询"` → `"knowledge"`。
- 其余真正的跨知识+业务复合诉求 → `"hybrid_prefetch"`。

## 2. 前置分析 Prompt 边界收紧（`app/core/prompts.py`）
在 `TURN_ANALYSIS_SYSTEM` 增加清晰的单标克制规则与边界示例：
- 单一诉求只输出 1 个最精准主标签，仅当一句话包含两个彼此独立的诉求（如“查单+问发票规则”）时才多标；
- 明确实时商品售价/价格/库存/是否有货归 `"订单"`（触发 `query_product` 工具），而非静态政策 `"商品咨询"`。
