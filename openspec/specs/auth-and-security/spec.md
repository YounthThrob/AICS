# Spec: auth-and-security

> 归档自 `2026-12-03-change-01-auth-and-data-isolation`

## Requirements

### Requirement: 统一身份认证与 RBAC 隔离
系统 SHALL 对所有 HTTP API 强制执行身份认证与角色权限校验，且禁止 C 端接口信任客户端请求体中传入的 `user_id`。

#### Scenario: 未携带有效凭证访问客服接口
- **GIVEN** 客户端未携带 `Authorization` 请求头或携带已过期/篡改的 JWT
- **WHEN** 客户端请求 `POST /api/chat` 或 `GET /api/conversations`
- **THEN** 系统 MUST 返回 HTTP `401 Unauthorized` 且不执行任何图编排或数据库查询

#### Scenario: 普通买家尝试访问运营后台接口
- **GIVEN** 已认证用户角色为 `customer`
- **WHEN** 客户端请求 `POST /api/review/1/approve` 或 `POST /api/kb/chunks`
- **THEN** 系统 MUST 返回 HTTP `403 Forbidden`

#### Scenario: 生产环境禁用公网触发危险运维作业
- **GIVEN** 应用运行在生产模式（`ENV=production`）
- **WHEN** 任何客户端请求 `POST /api/jobs/kb-reset`
- **THEN** 系统 MUST 返回 HTTP `404 Not Found` 且不执行任何子进程命令

### Requirement: 全链路资源归属校验与写操作幂等
系统 SHALL 在会话读写、中断续跑、退款提交及订单类工具（含 MCP 工具）执行前校验资源归属，并对写接口执行幂等保护。

#### Scenario: 买家尝试接管他人会话或续跑他人中断
- **GIVEN** 会话 `cid=100` 归属 `user_A`，当前认证用户为 `user_B`
- **WHEN** `user_B` 请求 `GET /api/conversations/100/messages` 或 `POST /api/actions/resume`（`conversation_id=100`）
- **THEN** 系统 MUST 拒绝访问并返回 `404`（不泄露会话存在性），且不修改 `cid=100` 的状态

#### Scenario: 买家绕过 Agent 直接调用退款接口提交他人订单
- **GIVEN** 当前认证用户为 `user_B`，订单 `9999` 不属于 `user_B`
- **WHEN** `user_B` 直接请求 `POST /api/actions/create-refund`（`order_id="9999"`）
- **THEN** 系统 MUST 返回 HTTP `403 Forbidden` 且不写入任何退款工单

#### Scenario: 买家通过 MCP 售后工具查询他人订单保修/退货进度
- **GIVEN** 当前认证用户为 `user_B`，订单 `9999` 不属于 `user_B`
- **WHEN** Agent 在执行步调用 MCP 工具 `query_warranty(order_id="9999")` 或 `query_return_status(order_id="9999")`
- **THEN** 执行引擎 MUST 在调用 MCP Server 前拦截该请求并返回统一错误 `order_not_owned`

#### Scenario: 退款接口重复提交触发幂等保护
- **GIVEN** 当前认证用户为 `user_A`，携带 `Idempotency-Key: idem-001` 成功提交订单 `1001` 的退款申请并获得工单号 `TK-001`
- **WHEN** `user_A` 携带相同 `Idempotency-Key: idem-001` 再次请求 `POST /api/actions/create-refund`
- **THEN** 系统 MUST 不创建新工单，直接返回原有的 `TK-001`

### Requirement: 内容安全护栏、日志脱敏与防注入
系统 SHALL 对高风险输入/输出执行安全拦截，对日志中的 PII 脱敏，并对 Milvus 过滤参数防注入。

#### Scenario: 日志落盘自动脱敏 PII
- **GIVEN** 用户消息包含手机号 `13812345678`
- **WHEN** 系统记录 `history_ctx` 或 `model_ctx` 日志
- **THEN** 日志文件中 MUST 不出现明文 `13812345678`，仅保留脱敏格式 `138****5678`

#### Scenario: Milvus category 参数包含注入字符
- **GIVEN** 检索请求传入 `category='运费" || id > 0 || category == "'`
- **WHEN** `milvus_client._cat_expr` 构造过滤表达式
- **THEN** 系统 MUST 拒绝非法字符或安全转义，确保不会绕过品类过滤返回越权/全量数据
