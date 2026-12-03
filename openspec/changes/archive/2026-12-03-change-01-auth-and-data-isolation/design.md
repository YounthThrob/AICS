# Design: 统一身份认证、RBAC 与全链路安全护栏

## 1. 认证与 RBAC 模型
- **Token 机制**：`Authorization: Bearer <JWT>`，Payload 包含 `sub`（`user_id`）、`role`（`customer | csr | kb_operator | admin`）、`exp`。开发测试环境可通过显式开关 `AUTH_DEV_BYPASS=false`（默认关闭）控制。
- **路由分层**：
  - C 端业务路由（`/api/chat`, `/api/agent`, `/api/conversations/*`, `/api/actions/*`, `/api/feedback`）：要求 `role in {"customer", "admin"}`，忽略请求体中的 `user_id`，统一使用 `current_user.user_id`。
  - B 端知识与审核路由（`/api/kb/*`, `/api/review/*`, `/api/topics/*`, `/api/rageval/*`）：要求 `role in {"kb_operator", "admin"}`。
  - 运维观测路由（`/api/observability/*`, `/api/acceptance/*`）：要求 `role == "admin"`。
  - `/api/jobs/*`：在生产模式下**默认不挂载**，彻底消除 Web 进程直接 `make kb-reset` 的攻击面。

## 2. 资源归属与写操作幂等
- **会话归属**：`runtime._ensure_conversation(user_id, cid)` 及 `conversations.list_messages`、`runtime.stream_resume` 均强制校验 `conv.user_id == current_user.user_id`，不匹配统一返回 `404`（避免暴露他人会话 ID 存在性）。
- **订单归属全覆盖**：
  - `/api/actions/create-refund` 在写库前强制调用 `owns_order(current_user.user_id, req.order_id)`。
  - `engine.py` 对所有含 `order_id` 参数的工具（含 MCP 工具 `query_warranty`、`query_return_status`）在执行前统一执行 `owns_order` 前置守卫，不再仅依赖内置工具自觉校验。
- **幂等键**：`POST /api/actions/create-refund` 与 `POST /api/actions/create-ticket` 要求请求头 `Idempotency-Key`（TTL 24h，存 Redis 或 MySQL 唯一索引），重复提交直接返回首次创建的 `ticket_no`。

## 3. Guardrails、PII 脱敏与过滤防注入
- **输入/输出护栏**：在 `runtime.run_turn` / `stream_turn` 入口和最终输出前挂接 `app/core/guardrails.py`（支持敏感词/越狱正则规则 + 可插拔外部合规 API）。
- **日志 PII 脱敏**：在 `app` Logger 上挂载 `PIIRedactFilter`，对手机号（11 位）、身份证号（18 位）、银行卡号做中间位掩码处理后再落盘。
- **Milvus 过滤安全**：`milvus_client._cat_expr(category)` 对 `category` 仅允许白名单字符集（中英文、数字、下划线、连字符）并转义双引号与反斜杠，非法字符直接拒绝或忽略过滤。
