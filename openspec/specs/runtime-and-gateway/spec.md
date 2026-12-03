# Spec: runtime-and-gateway

> 归档自 `2026-12-03-change-04-scalable-runtime-and-llm-gateway`

## Requirements

### Requirement: 分布式会话互斥锁与多副本 Checkpointer
系统 SHALL 支持多副本共享 Checkpointer，并对同一 `conversation_id` 的并发请求执行互斥保护。

#### Scenario: 用户双击连续发送两条消息
- **GIVEN** 会话 `cid=200` 正在处理第一条流式请求并持有互斥锁
- **WHEN** 同一用户在处理完成前再次发送请求到 `POST /api/chat`（`conversation_id=200`）
- **THEN** 系统 MUST 拒绝并发写入并返回清晰提示（HTTP `409` 或 SSE error 事件“上一条消息正在处理中”），不得破坏 Checkpointer 状态

### Requirement: MCP 工具发现缓存与熔断降级
系统 SHALL 在热路径从缓存读取 MCP 工具清单，并对异常 MCP Server 执行熔断，避免阻塞对话主链路。

#### Scenario: 单台 MCP Server 假死不拖垮在线对话
- **GIVEN** `logistics` MCP Server 响应延迟超过超时阈值（连续失败 3 次）触发熔断，`aftersales` Server 正常
- **WHEN** 用户发起新一轮对话进入 `main_agent` 与 `agent_tools`
- **THEN** 获取工具清单耗时 MUST 小于 50ms，且系统照常加载内置工具与 `aftersales` 工具完成对话

### Requirement: 上游模型连接池、超时、主备降级与限流
系统 SHALL 对 LLM/Rerank/Embedding 复用连接池、强制超时上限，并在主模型不可用时自动降级至备用模型，同时对异常高频请求限流。

#### Scenario: 主聊天模型返回 502 时自动切换备用模型
- **GIVEN** 系统配置了主模型与备用模型，主模型上游返回 `502 Bad Gateway`
- **WHEN** 用户发起对话请求
- **THEN** 网关层 MUST 自动降级调用备用模型并正常返回答复，同时在日志/Langfuse 中记录降级事件

#### Scenario: 单用户触发速率限制
- **GIVEN** 单用户限流阈值为每分钟 20 次
- **WHEN** 同一用户在 1 分钟内发起第 21 次请求
- **THEN** 系统 MUST 直接返回 HTTP `429 Too Many Requests` 且不消耗上游模型 Token

### Requirement: 多查询检索并发化
系统 SHALL 并发执行多子句及多扩写查询检索，不再串行排队。

#### Scenario: 一问多意图拆分为 3 个子句检索
- **GIVEN** 用户问题被拆分为 3 个子句，单次检索耗时 80ms
- **WHEN** 执行 `search_knowledge`
- **THEN** 3 次子查询 MUST 经 `asyncio.gather` 并发执行，总耗时接近单次检索耗时而非 3 倍叠加
