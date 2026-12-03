# Spec: intent-and-rag

> 归档自 `2026-12-03-change-03-multi-intent-hybrid-routing`

## Requirements

### Requirement: 多标签复合意图识别与带情绪业务处理
系统 SHALL 支持单轮识别多个意图及情绪标记，并对复合诉求与带情绪的业务诉求一次完成处理。

#### Scenario: 带情绪的复合诉求（抱怨 + 查物流 + 问运费）
- **GIVEN** 用户拥有订单 `1001`
- **WHEN** 用户发送“快递一周没动太坑了，帮我看看 1001 到哪了，另外退货运费谁出？”
- **THEN** 系统 MUST 识别出 `intents` 同时包含 `物流` 与 `商品咨询` 且 `high_emotion=true`，不得直接走纯投诉模板截断；最终回复 MUST 包含情绪安抚、订单 `1001` 物流查询结果及带引用编号的退货运费政策

#### Scenario: 保修与退货进度查询不再误入退款判定链
- **GIVEN** 用户拥有订单 `1001`
- **WHEN** 用户询问“我的猫爬架坏了能保修吗”或“订单 1001 退货审核到哪一步了”
- **THEN** 系统 MUST 将其路由至业务工具调用（`query_warranty` / `query_return_status`），不得注入 `REFUND_JUDGE_HINT` 或误弹退款申请表单

### Requirement: 知识检索必须使用指代消解结果并统一置信度闸门
系统 SHALL 在所有知识检索路径中统一使用 `resolved_query`、四信号置信度闸门与低置信落池机制。

#### Scenario: 多轮指代追问走知识检索
- **GIVEN** 上一轮用户查询了订单 `1001`（商品：智能猫砂盆）
- **WHEN** 本轮用户追问“它支持七天无理由吗”
- **THEN** `retrieve_knowledge` MUST 使用包含“智能猫砂盆”的 `resolved_query` 执行检索，而非原始文本“它支持七天无理由吗”

#### Scenario: 业务路调用 query_faq 证据不足时同步落低置信池
- **GIVEN** 用户在业务路提问触发 Agent 调用 `query_faq`，且检索四信号置信度低于 `0.26`
- **WHEN** `query_faq` 返回 `sufficient=False`
- **THEN** 系统 MUST 与知识路保持一致，将该问题及 Top-3 召回快照写入 `low_confidence_questions` 池
