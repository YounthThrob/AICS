# Design: 人工坐席接管状态机与全周期工单闭环

## 1. 会话托管状态机 (`handover_status`)
```
AI_HOSTED ──(用户点转人工 / 高危升级)──▶ QUEUING ──(坐席接入)──▶ HUMAN_HOSTED
    ▲                                                                  │
    └────────────────────(坐席点击结束人工/交回 AI)────────────────────┘
```
- **API 端点**：
  - `POST /api/actions/transfer-human`（C 端）：将会话置为 `QUEUING`，生成交接快照（历史摘要 + 最近关联 `order_id` + 诉求标签），入人工排队队列。
  - `POST /api/handover/{cid}/accept`（`csr` 角色）：坐席接入，状态置为 `HUMAN_HOSTED`，绑定 `assigned_agent_id`，返回交接快照。
  - `POST /api/handover/{cid}/reply`（`csr` 角色）：坐席发消息落 `messages` 表（`role="human_agent"`）并推送给前端。
  - `POST /api/handover/{cid}/release`（`csr` 角色）：结束人工服务，状态恢复 `AI_HOSTED`。
- **AI 静音守卫**：`runtime.run_turn` / `stream_turn` 入口检查 `conv.handover_status`，若为 `QUEUING` 或 `HUMAN_HOSTED`，仅落库用户消息并转发坐席通道，**严禁调用 LangGraph / LLM**。

## 2. 全字段工单模型与自助查询工具
- 扩展 `tickets` 表：`user_id VARCHAR(64)`、`order_id VARCHAR(64) NULL`、`priority ENUM('low','normal','high','urgent')`、`attachment_urls JSON NULL`、`status ENUM('open','processing','resolved','closed')`、`resolution_note TEXT NULL`。
- 统一 `ticket_type` 枚举为 `Literal["售后", "退款", "投诉", "咨询"]`，消除 `create_ticket` 与 `/api/actions/create-refund` 的口径分裂。
- 新增 `query_ticket_status(ticket_no: str | None, user_id: InjectedToolArg)` 工具：按 `user_id` 校验归属，支持按工单号或列出本人最近 5 条工单状态与处理进展。
