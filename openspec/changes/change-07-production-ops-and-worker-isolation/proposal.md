# Change: 独立异步 Worker 队列与生产级运维基建

- **Change ID**: `change-07-production-ops-and-worker-isolation`
- **Phase**: Phase 3 (P2 运维可观测与工程化基建)
- **关联问题**: P2-4, P2-5

## Value Statement（价值陈述）
- **平台运维与算法工程师**可以通过独立异步 Worker 队列、容器化部署、健康探针与结构化日志运维线上客服系统，从而防止离线重任务拖垮在线服务并具备可观测、可平滑迁移的生产运维能力。

## Why
1. **在线与离线任务无隔离**：当前 `app/core/jobs.py` 在 Web 进程内直接 `create_subprocess_exec("make", ...)` 跑模型训练、评估和建库（易 OOM 拖垮线上且强依赖 POSIX `killpg`）；`summarizer.py` 的 `_running` 防抖字典在进程内存里，多实例冲突且重启丢失任务。
2. **缺少生产运维基建**：缺少 `/healthz` 和 `/readyz` 探针；本地 `FileHandler` 无日志轮转会打满磁盘且缺 `request_id`/`trace_id` JSON 结构化日志；缺 Alembic 数据库版本化迁移、应用生产 Dockerfile 与密钥外置管理；仓库残留临时调试文件（`tmp-*`）。

## What Changes
- 引入独立异步任务队列（ARQ/Redis Worker），承接会话滚动摘要（`summarizer`）、飞轮批处理、Outbox 同步及离线评估任务，使用 Redis 分布式防抖锁替代进程内存字典，并与 Web 容器资源隔离。
- 新增 `GET /healthz`（存活探针）与 `GET /readyz`（就绪探针，检查 MySQL / Milvus / Redis / Checkpointer 连通性）。
- 日志升级为 JSON 结构化输出（stdout + `RotatingFileHandler`），通过 ASGI 中间件全链路注入 `request_id` / `trace_id`。
- 引入 Alembic 管理 MySQL 表结构迁移；新增生产多阶段 `Dockerfile` 与安全 `docker-compose.prod.yml`（密码密钥全部通过环境变量/Secret 注入）；清理仓库 `tmp-*` 调试文件。

## Impact
- **Affected Specs**: `ops-and-workers`
- **Affected Code**: `app/main.py`, `app/core/summarizer.py`, `app/core/jobs.py`, `app/worker.py` (new), `alembic/` (new), `Dockerfile` (new), `docker-compose.yml`
