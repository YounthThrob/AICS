# Change: 人工坐席接管状态机与全周期工单闭环

- **Change ID**: `change-05-human-handover-and-ticket-closure`
- **Phase**: Phase 3 (P2 客服业务闭环)
- **关联问题**: P2-1

## Value Statement（价值陈述）
- **C端买家与人工客服坐席**可以通过完整的 AI/人工会话托管状态机与全字段工单系统完成无缝转接与进度追踪，从而消除人工介入时 AI 插嘴的问题并实现售后工单的自助闭环。

## Why
1. **转人工为假闭环**：当前 `transfer_human` 只是纯前端按钮，后端没有会话托管权切换逻辑，人工客服介入后 AI 仍会继续自动回复，且坐席拿不到历史对话摘要与关联订单上下文。
2. **工单能力不闭环**：当前工单仅记录 `description` 与 `ticket_type`（`售后/投诉/咨询`），缺少 `user_id`、`order_id`、`priority`（SLA）、货损凭证附件，退款接口写入的 `ticket_type="退款"` 与工具枚举不一致，且买家无法自助查询已建工单的处理进度。

## What Changes
- 在 `conversations` 表引入托管状态字段 `handover_status`（`AI_HOSTED | QUEUING | HUMAN_HOSTED | CLOSED`）及 `assigned_agent_id`，建立完整的转人工/坐席接管/归还 AI 状态机。
- 转人工时自动生成坐席交接包（最近摘要 + 关联订单号 + 情绪标记），并在 `QUEUING` / `HUMAN_HOSTED` 状态下屏蔽 AI 自动回复，改为将买家消息实时转发至坐席消息流。
- 扩展 `tickets` 表字段（`user_id`, `order_id`, `priority`, `attachment_urls`, `status`），统一 `ticket_type` 枚举（`售后/退款/投诉/咨询`），并新增内置只读工具 `query_ticket_status` 供买家自助查进度。

## Impact
- **Affected Specs**: `handover-and-tickets`
- **Affected Code**: `app/db/models.py`, `app/db/repository.py`, `app/api/actions.py`, `app/api/handover.py` (new), `app/graph/runtime.py`, `app/tools/builtin/tickets.py`
