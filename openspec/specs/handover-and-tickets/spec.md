# Spec: handover-and-tickets

> 归档自 `2026-12-03-change-05-human-handover-and-ticket-closure`

## Requirements

### Requirement: AI/人工会话托管状态机与静音互斥
系统 SHALL 维护会话的托管状态，确保人工排队及接管期间 AI 保持静音，并为坐席提供上下文交接摘要。

#### Scenario: 人工接管期间买家继续发消息不触发 AI 插嘴
- **GIVEN** 会话 `cid=300` 已由坐席接入，状态为 `HUMAN_HOSTED`
- **WHEN** 买家向 `POST /api/chat` 发送新消息“我把破损照片发过来了”
- **THEN** 系统 MUST 仅保存该消息并投递给坐席通道，MUST NOT 调用 LangGraph 或生成任何 AI 回复

#### Scenario: 坐席结束服务后会话平滑交回 AI
- **GIVEN** 会话 `cid=300` 处于 `HUMAN_HOSTED`
- **WHEN** 坐席调用 `POST /api/handover/300/release`
- **THEN** 会话状态 MUST 恢复为 `AI_HOSTED`，买家后续提问重新由智能客服接管响应

### Requirement: 全字段工单与买家自助进度查询
系统 SHALL 统一工单类型枚举、保存订单与凭证字段，并提供归属校验的工单进度查询工具。

#### Scenario: 买家自助查询本人售后工单进度
- **GIVEN** 买家 `user_A` 名下存在工单 `TK-100`（关联订单 `1001`，状态 `processing`）
- **WHEN** `user_A` 询问“我昨天提交的工单处理得怎么样了”
- **THEN** Agent MUST 调用 `query_ticket_status` 返回 `TK-100` 的最新状态，且不得返回其他用户的工单信息
