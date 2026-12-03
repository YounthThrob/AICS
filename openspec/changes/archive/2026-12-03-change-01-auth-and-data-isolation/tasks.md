# Tasks: change-01-auth-and-data-isolation

- [x] 1. 实现 `app/core/auth.py`：JWT 签发/验签、FastAPI `get_current_user` 与 `require_roles(...)` 依赖。
- [x] 2. 改造 C 端路由（`chat.py`, `agent.py`, `conversations.py`, `actions.py`, `feedback.py`）：强制注入 `current_user`，移除对请求体 `user_id` 的信任。
- [x] 3. 改造 B 端路由（`kb.py`, `review.py`, `topics.py`, `rageval.py`, `observability.py`, `acceptance.py`, `admin.py`）：绑定 RBAC 角色守卫；在 `main.py` 生产配置下移除 `/api/jobs` 挂载。
- [x] 4. 补齐资源归属校验：`runtime._ensure_conversation`、`runtime.resume_turn`/`stream_resume`、`conversations.list_messages`、`actions.create_refund_action` 均校验 `user_id` 归属。
- [x] 5. 在 `app/tools/engine.py` 为含 `order_id` 的只读/写工具（含 MCP 工具）增加统一 `owns_order` 前置守卫。
- [x] 6. 为 `/api/actions/create-refund` 与 `/api/actions/create-ticket` 增加 `Idempotency-Key` 幂等表/缓存与去重逻辑。
- [x] 7. 实现 `app/core/guardrails.py`（输入越狱/违规检测 + 输出合规检查）及 `PIIRedactFilter` 日志脱敏过滤器。
- [x] 8. 加固 `app/kb/milvus_client.py` 的 `_cat_expr`，防止过滤表达式注入。
- [x] 9. 编写安全与越权自动化测试集 `tests/test_security_auth_idor.py`，覆盖全部 Scenario 并通过 `pytest`。
