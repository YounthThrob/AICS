# Spec: ops-and-workers

> 归档自 `2026-12-03-change-07-production-ops-and-worker-isolation`

## Requirements

### Requirement: 独立异步 Worker 与分布式防抖
系统 SHALL 将异步摘要与离线批处理任务卸载至独立 Worker 队列，并通过去重键防抖保证不重复执行。

#### Scenario: 同一会话摘要不重复入队
- **GIVEN** 会话 `cid=500` 满足摘要触发阈值
- **WHEN** 连续两次以 `dedup_key="summary:500"` 入队至 Worker 队列
- **THEN** 第二次入队 MUST 被防抖拦截，仅执行一次摘要任务；消费完毕后允许后续新轮次重新入队

### Requirement: 健康检查探针与结构化追踪日志
系统 SHALL 提供存活与就绪探针，并在全链路日志中输出带 `request_id` 的 JSON 结构化日志。

#### Scenario: 核心依赖不可用时就绪探针返回 503
- **GIVEN** MySQL 暂时不可达
- **WHEN** 负载均衡器/K8s 请求 `GET /readyz`
- **THEN** 系统 MUST 返回 HTTP `503 Service Unavailable` 并指明异常依赖项，同时 `GET /healthz` 仍返回 `200`

#### Scenario: 单次请求全链路日志携带统一 request_id
- **GIVEN** 客户端发送带 `X-Request-ID: req-abc-123` 的请求到 `GET /healthz`
- **WHEN** 请求经过中间件与日志记录器
- **THEN** 响应头与 JSON 日志记录 MUST 均包含 `"request_id": "req-abc-123"`，且本地日志文件受轮转上限约束
