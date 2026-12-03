# Change: 多副本扩展运行时、并发检索与 LLM/MCP 网关治理

- **Change ID**: `change-04-scalable-runtime-and-llm-gateway`
- **Phase**: Phase 2 (P1 扩展性、高并发与高可用)
- **关联问题**: P1-1, P1-2(检索与 MCP 阻塞), P1-3

## Value Statement（价值陈述）
- **平台运维工程师**可以在多副本水平扩展与上游模型/MCP 抖动场景下稳定承载高并发客服流量，从而保障会话状态不串扰、检索与工具发现不阻塞且系统具备自动降级自愈能力。

## Why
1. **无法水平扩展且存在会话竞态**：`AsyncSqliteSaver` 依赖本地单机文件，多 Worker/多容器部署会锁库与状态分裂；同会话并发提交或 `interrupt` 态发新消息无互斥保护。
2. **检索与 MCP 热路径阻塞**：多子句与退款扩写检索串行循环；Milvus 固定在 `max_workers=1` 单线程排队；每步 ReAct 串行现拉全量 MCP 清单且无缓存/熔断，单台 MCP 假死每步阻塞 20 秒。
3. **上游调用缺少生产治理**：每次调用重建 `ChatOpenAI` / `httpx.AsyncClient` 连接池；LLM 无超时、无主备降级；Rerank 最坏阻塞数分钟；全链路无限流。

## What Changes
- 抽象可插拔 Checkpointer 工厂（本地开发保留 SQLite，生产支持 `AsyncPostgresSaver` / Redis），并引入基于 Redis 的 `conversation_id` 分布式会话锁与 `interrupt` 态重入策略。
- 检索侧改用 `asyncio.gather` 并发执行多子句/多扩写查询；Milvus 升级为原生 `AsyncMilvusClient` 解除单线程瓶颈。
- MCP 客户端升级为启动预加载 + 后台 TTL 定时刷新 + 失败熔断器（Circuit Breaker），热路径直接读内存缓存。
- 统一封装 LLM/Embedding/Rerank 网关客户端：复用持久 `httpx.AsyncClient` 连接池、强制超时与重试上限、配置主备模型自动降级、并接入 Redis 滑动窗口限流。

## Impact
- **Affected Specs**: `runtime-and-gateway`
- **Affected Code**: `app/config.py`, `app/graph/runtime.py`, `app/core/llm.py`, `app/core/rerank.py`, `app/core/embeddings.py`, `app/core/retrieval.py`, `app/kb/milvus_client.py`, `app/tools/mcp_client.py`
