# Design: 多副本扩展运行时与 LLM/MCP 网关治理

## 1. 分布式 Checkpointer 与会话锁
- **Checkpointer 工厂**：根据 `settings.checkpointer_backend`（`sqlite | postgres | redis`）初始化对应持久化 Saver；多副本部署强制要求 `postgres` 或 `redis`。
- **会话级分布式锁**：在 `runtime.run_turn` / `stream_turn` / `resume_turn` / `stream_resume` 入口获取 Redis 锁 `lock:conv:{cid}`（TTL 60s，带看门狗续期或快速失败返回 `429/409`“上一条消息正在处理中，请稍候”）。
- **中断态重入策略**：若当前 `thread_id` 处于 `interrupt` 挂起态，而用户通过 `/api/chat` 发来新文本消息，显式先以 `{"cancelled": True}` 取消未决中断或提示用户先完成当前卡片确认，避免状态机错乱。

## 2. 并发检索与异步 Milvus
- `retrieval.search_knowledge` 的多子句检索与 `retrieve_policy` 的多扩写查询均改为 `asyncio.gather(..., return_exceptions=True)` 并发执行，单条子查询失败记录告警但不拖垮整体。
- `milvus_client.py` 迁移至 `pymilvus.AsyncMilvusClient`，移除 `ThreadPoolExecutor(max_workers=1)` 全局单线程瓶颈。

## 3. MCP 清单缓存与熔断器
- `mcp_client.py` 维护进程内快照 `_cached_specs`（按 server 维度记录 `specs`、`updated_at`、`consecutive_failures`、`circuit_open_until`）：
  - 服务启动 `lifespan` 异步预拉一次，后台协程每 `MCP_REFRESH_INTERVAL=60s` 并发刷新；
  - 单台 Server 连续失败 ≥ 3 次触发熔断（跳过探测 `60s`，到期半开试探）；
  - `main_agent` 与 `agent_tools` 热路径直接读取缓存（O(1)，零网络等待）。

## 4. LLM / Rerank / Embedding 网关与限流
- 共享长生命周期 `httpx.AsyncClient`（配置 `limits=httpx.Limits(max_connections=100, max_keepalive_connections=20)`），避免每次调用新建客户端。
- 严格超时：Chat 首包/读超时 `30s`、Embedding `10s`、Rerank 单次 `8s`（最多重试 1 次）。
- 主备模型降级：配置 `CHAT_FALLBACK_MODEL` / `CHAT_FALLBACK_BASE_URL` / `CHAT_FALLBACK_API_KEY`，主上游超时或 5xx/429 重试耗尽后自动切换备用模型。
- 限流中间件：基于 Redis 滑动窗口按 `user_id`（如 20 req/min）与全局并发信号量限流，超限返回 `429 Too Many Requests`。
