# Change: P1 路由精准度优化与商品工具触发修正

- **Change ID**: `change-16-routing-precision-and-product-tool`
- **Phase**: Agent Optimization P1 (路由与工具轨迹精准化)

## Value Statement（价值陈述）
- **电商客服用户与算法工程师**可以获得精准的单/多标签意图分流与实时商品查询工具触发，从而防止单一退款/物流/保修/建工单诉求误入 `hybrid_prefetch` 绕过确定性状态机，并确保实时售价与库存查询正确调用 `query_product`。

## Why
1. 在线 88 条基线评测（`eval_runs id=2`）暴露出 13 条由前置分析与路由引起的失败：
   - `TURN_ANALYSIS_SYSTEM` 未约束单诉求克制多标，导致 `["订单", "物流"]`、`["订单", "退款申请"]`、`["订单", "保修维修"]`、`["订单", "人工"]` 误入 `hybrid_prefetch`，既增加延迟又使退款流与建工单确认流失效；
   - `routing.py` 对纯业务多标签（不含 `商品咨询`）也落入 `hybrid_prefetch`，且 `["订单", "退款申请"]` 会绕过 `fetch_order -> retrieve_policy` 确定性退款链；
   - 实时商品价格/库存问句（`TL-009/010/011`）被归类为纯政策 `商品咨询` 走 `knowledge` 零工具路径，未调用 `query_product`。

## What Changes
- 优化 `app/core/prompts.py` 中 `TURN_ANALYSIS_SYSTEM`：明确单诉求克制多标原则、常见易混意图边界以及实时商品查价/查库存走业务工具。
- 优化 `app/graph/routing.py` 中 `route_by_intent`：
  - 含 `退款申请` 且不含 `商品咨询` 的多标签（如 `["订单", "退款申请"]`）确定性路由至 `refund_flow`；
  - 全部非投诉标签均属于业务工具类（`_BUSINESS_INTENTS`）时直接路由至 `business`，不空走 `hybrid_prefetch`。
- 新增/扩展 `tests/test_multi_intent_routing.py` 覆盖新路由确定性边界。

## Impact
- **Affected Specs**: `routing-precision`
- **Affected Code**: `app/core/prompts.py`, `app/graph/routing.py`, `tests/test_multi_intent_routing.py`
