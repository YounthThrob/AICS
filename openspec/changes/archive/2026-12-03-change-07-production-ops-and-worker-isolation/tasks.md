# Tasks: change-07-production-ops-and-worker-isolation

- [x] 1. 新增 `app/worker.py`（独立异步 Worker 队列与 `dedup_key` 防抖调度器），解耦后台摘要与飞轮批处理任务。
- [x] 2. 新增 `app/api/health.py`（`GET /healthz` 与 `GET /readyz`），并在 `app/main.py` 挂载及完善 `lifespan` 优雅停机资源释放。
- [x] 3. 新增 `app/core/logging_utils.py`（`RequestIDMiddleware` + `JsonLogFormatter`），在 `app/main.py` 升级为 JSON 结构化日志与 `RotatingFileHandler` 轮转。
- [x] 4. 编写生产多阶段 `Dockerfile` 与安全外置密钥的 `docker-compose.prod.yml`，清理仓库根目录残留的 `tmp-*` 调试文件。
- [x] 5. 编写探针、请求追踪日志与 Worker 入队测试 `tests/test_ops_and_workers.py`。
