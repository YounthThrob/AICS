# Tasks: change-04-scalable-runtime-and-llm-gateway

- [ ] 1. 在 `app/config.py` 新增 Checkpointer 后端配置、Redis URL、MCP TTL/熔断参数、LLM 超时与主备模型配置、限流配额配置。
- [ ] 2. 改造 `app/graph/runtime.py`：实现可插拔 Checkpointer 工厂、Redis 会话级分布式锁，以及 `interrupt` 态收到新消息的保护处理。
- [ ] 3. 改造 `app/core/retrieval.py`、`app/graph/nodes.py` 与 `app/kb/milvus_client.py`：多查询 `asyncio.gather` 并发化，并迁移至 `AsyncMilvusClient`。
- [ ] 4. 改造 `app/tools/mcp_client.py`：实现启动预热、后台并发 TTL 刷新与单 Server 熔断器，热路径零同步探测。
- [ ] 5. 重构 `app/core/llm.py`、`app/core/rerank.py`、`app/core/embeddings.py`：复用全局 `httpx.AsyncClient` 连接池、配置严格超时与 Chat 主备模型自动降级。
- [ ] 6. 新增基于 Redis 的用户级限流中间件并在 `app/main.py` 挂载。
- [ ] 7. 编写并发锁、MCP 熔断、主备降级与并发检索测试 `tests/test_runtime_scalability_gateway.py`。
