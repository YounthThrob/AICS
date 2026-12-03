# Tasks: change-05-human-handover-and-ticket-closure

- [x] 1. 在 `app/core/handover.py` 实现 `AI_HOSTED → QUEUING → HUMAN_HOSTED → AI_HOSTED` 会话托管状态机与交接摘要数据结构。
- [x] 2. 在 `app/graph/runtime.py` 入口增加 `handover.is_ai_muted` 守卫：非 `AI_HOSTED` 态只落消息转发坐席，不触发 AI 推理。
- [x] 3. 新增 `app/api/handover.py` 与 `POST /api/actions/transfer-human`，实现转人工、坐席接入（带交接摘要包）、坐席回复、归还 AI 全流程接口并加 `csr` RBAC 校验。
- [x] 4. 更新 `app/schemas/actions.py`、`app/db/repository.py` 与 `app/tools/builtin/tickets.py`：支持 `order_id`、`priority`、`attachment_urls`，统一 `ticket_type` 枚举，并注册新内置只读工具 `query_ticket_status`。
- [x] 5. 编写状态机互斥与工单闭环测试 `tests/test_handover_and_tickets.py`。
