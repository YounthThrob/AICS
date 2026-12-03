# Design: 独立异步 Worker 队列与生产级运维基建

## 1. 独立异步 Worker（ARQ + Redis）
- 新增 `app/worker.py` 定义独立 Worker 进程，注册异步任务：
  - `task_summarize_conversation(cid)`：配合 Redis 分布式锁 `lock:summary:{cid}` 防抖，替代 `summarizer._running` 内存字典；Web 进程仅调用 `redis_pool.enqueue_job(...)`，实现进程解耦与重启不丢任务。
  - `task_process_flywheel(limit)` 与 `task_sync_kb_outbox()`：定时/按需由 Worker 执行。
  - 离线重任务（训练/评估）在独立计算容器或 CI/CD Job 中触发，彻底移除 Web 进程内 `make` 子进程执行。

## 2. 健康探针与优雅停机
- `GET /healthz`：轻量返回 `200 {"status": "ok"}`（供 K8s livenessProbe）。
- `GET /readyz`：并发探活 MySQL（`SELECT 1`）、Redis（`PING`）、Milvus（集合已加载）、Checkpointer；任一核心依赖不可用返回 `503 Service Unavailable` 及各组件状态明细（供 K8s readinessProbe）。
- FastAPI `lifespan` 关闭阶段：安全关闭 Checkpointer、Redis 连接池、全局 `httpx.AsyncClient` 与 MySQL Engine（`await engine.dispose()`）。

## 3. 结构化日志、Alembic 与容器化
- 引入 `contextvars` 维护 `request_id` / `conversation_id`；日志格式统一为 JSON（含 `ts`, `level`, `logger`, `request_id`, `msg`），生产默认写 stdout，本地文件采用 `RotatingFileHandler(maxBytes=50MB, backupCount=5)`。
- 初始化 `alembic/` 并以现有 `sql/` 建表脚本为基线版本（revision `0001_initial`），后续 v2.0 表结构变更全部走 Alembic 迁移。
- 编写基于 `uv` 的多阶段 `Dockerfile`（非 root 用户运行）；`docker-compose.prod.yml` 移除硬编码 `root/root` 与 `minioadmin`，改为必填环境变量引用；清理 `tmp-ctx-probe.*` 与 `tmp-lesson17.txt`。
