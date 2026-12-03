# Spec Delta: ops-and-workers

## ADDED Requirements

### Requirement: 独立异步 Worker 与分布式防抖
系统 SHALL 将异步摘要与离线批处理任务卸载至独立 Worker 队列，并通过分布式锁保证多实例下不重复执行。

#### Scenario: 多实例并发结束对话不重复触发同一会话摘要
- **GIVEN** Web 服务部署 2 个副本，对话 `cid=500` 满足摘要触发阈值
- **WHEN** 摘要触发检查入队至 Redis Worker 队列
- **THEN** 系统 MUST 通过 Redis 分布式锁确保同一时刻仅有一个 Worker 执行 `cid=500` 的摘要写入，且 Web 容器重启不会丢失已入队任务

### Requirement: 健康检查探针与结构化追踪日志
系统 SHALL 提供存活与就绪探针，并在全链路日志中输出带 `request_id` 的 JSON 结构化日志。

#### Scenario: 核心依赖不可用时就绪探针返回 503
- **GIVEN** MySQL 或 Redis 暂时不可达
- **WHEN** 负载均衡器/K8s 请求 `GET /readyz`
- **THEN** 系统 MUST 返回 HTTP `503 Service Unavailable` 并指明异常依赖项，同时 `GET /healthz` 仍返回 `200`

#### Scenario: 单次请求全链路日志携带统一 request_id
- **GIVEN** 客户端发送带 `X-Request-ID: req-abc-123` 的请求到 `POST /api/chat`
- **WHEN** 请求经过中间件、图编排节点与工具引擎
- **THEN** 所有产生的 JSON 日志记录 MUST 包含 `"request_id": "req-abc-123"` 且单文件大小受轮转上限约束
