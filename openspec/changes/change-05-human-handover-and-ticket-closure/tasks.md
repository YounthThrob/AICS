# Tasks: change-05-human-handover-and-ticket-closure

- [ ] 1. 在 `app/db/models.py` 与迁移脚本中为 `conversations` 新增 `handover_status`/`assigned_agent_id`，为 `tickets` 补齐 `user_id`/`order_id`/`priority`/`attachment_urls`/`status`/`resolution_note` 并统一 `ticket_type` 枚举。
- [ ] 2. 在 `app/graph/runtime.py` 入口增加 `handover_status` 守卫：非 `AI_HOSTED` 态只落消息与通知坐席，不触发 AI 推理。
- [ ] 3. 新增 `app/api/handover.py` 与 `POST /api/actions/transfer-human`，实现转人工、坐席接入（带交接摘要包）、坐席回复、归还 AI 全流程接口并加 `csr` RBAC 校验。
- [ ] 4. 更新 `app/tools/builtin/tickets.py` 与 `app/api/actions.py`：支持 `order_id`、`priority`、`attachment_urls`，并注册新内置只读工具 `query_ticket_status`。
- [ ] 5. 编写状态机互斥与工单闭环测试 `tests/test_handover_and_tickets.py`。
