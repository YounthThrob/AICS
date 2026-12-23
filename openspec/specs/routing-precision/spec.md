# Spec Delta: routing-precision

## ADDED Requirements

### Requirement: 确定性路由收敛避免误入 hybrid_prefetch
`route_by_intent` SHALL 在多标签均为业务工具意图时直接路由至 `business`，并在含退款申请且不含知识咨询时强制路由至 `refund_flow`。

#### Scenario: 订单+物流或订单+人工多标签直走 business
- **GIVEN** `analyze_turn` 返回 `intents=["订单", "物流"]` 或 `["订单", "人工"]` 或 `["订单", "保修维修"]`
- **WHEN** 调用 `route_by_intent(state)`
- **THEN** MUST 返回 `"business"` 而非 `"hybrid_prefetch"`

#### Scenario: 订单+退款申请多标签强制走 refund_flow
- **GIVEN** `analyze_turn` 返回 `intents=["订单", "退款申请"]`
- **WHEN** 调用 `route_by_intent(state)`
- **THEN** MUST 返回 `"refund_flow"` 以保证经过确定性退款资格校验
