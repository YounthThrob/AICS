# Tasks: change-07-production-ops-and-worker-isolation

- [ ] 1. 新增 `app/worker.py`（基于 ARQ/Redis），将 `summarizer.run_summary`、飞轮批处理与 Outbox 同步迁至独立 Worker，并用 Redis 锁替代内存 `_running` 防抖字典。
- [ ] 2. 在 `app/main.py` 新增 `GET /healthz` 与 `GET /readyz` 探针，并完善 `lifespan` 优雅停机资源释放。
- [ ] 3. 改造日志系统：新增 ASGI `RequestIDMiddleware`，配置 JSON 结构化日志与 `RotatingFileHandler` 轮转。
- [ ] 4. 初始化 Alembic 迁移目录并生成 v1.0 基线迁移脚本；为 v2.0 新增字段（`handover_status`, `tickets` 扩展字段, `kb_sync_outbox`）编写增量迁移。
- [ ] 5. 编写生产多阶段 `Dockerfile` 与 `docker-compose.prod.yml`（移除硬编码弱密码），清理 `python/tmp-*` 临时文件。
- [ ] 6. 编写探针、请求追踪日志与 Worker 入队测试 `tests/test_ops_and_workers.py`。
