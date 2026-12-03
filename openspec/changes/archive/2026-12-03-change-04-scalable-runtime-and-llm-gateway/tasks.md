# Tasks: change-04-scalable-runtime-and-llm-gateway

- [x] 1. 在 `app/config.py` 新增 Checkpointer 后端配置、Redis URL、MCP TTL/熔断参数、LLM 超时与主备模型配置、限流配额配置。
- [x] 2. 改造 `app/graph/runtime.py` 与 `app/core/session_lock.py`：实现会话级并发互斥锁，防止同会话并发竞态并在 API 端优雅返回 409 / SSE 提示。
- [x] 3. 改造 `app/core/retrieval.py` 与 `app/graph/nodes.py`：多子句检索与退款多扩写检索改为 `asyncio.gather` 并发执行。
- [x] 4. 改造 `app/tools/mcp_client.py`：实现按 Server 维度的并发拉取、TTL 缓存与连续失败熔断器，热路径零等待。
- [x] 5. 重构 `app/core/llm.py`、`app/core/rerank.py`、`app/core/embeddings.py`：复用全局 `httpx.AsyncClient` 连接池、配置严格超时与 Chat 主备模型自动降级。
- [x] 6. 新增基于滑动窗口的用户级限流模块 `app/core/rate_limit.py` 并在 `/api/chat`、`/api/agent` 挂载。
- [x] 7. 编写并发锁、MCP 熔断、主备降级、并发检索与限流测试 `tests/test_runtime_scalability_gateway.py`。
