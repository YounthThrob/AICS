# Change: 统一身份认证、RBAC 权限隔离与全链路安全护栏

- **Change ID**: `change-01-auth-and-data-isolation`
- **Phase**: Phase 1 (P0 安全止血)
- **关联问题**: P0-1, P0-2, P0-5

## Value Statement（价值陈述）
- **C端买家与B端运营人员**可以通过统一的身份认证、RBAC 权限校验与资源归属校验机制访问各自被授权的接口与数据，从而杜绝会话越权、退款越权、公网误清库及敏感信息泄露等安全资损风险。

## Why
当前 MewHelp 所有 API 均无认证鉴权：
1. 客户端可任意伪造 `user_id`，且会话读取、`/api/actions/resume`、`/api/actions/create-refund` 及售后 MCP 工具未做归属校验，存在严重水平越权（IDOR）和重复建退款单风险。
2. `/api/jobs` 直接暴露 `kb-reset`、`ch10-train` 等危险 `make` 命令，无鉴权即可清空生产数据库与向量库。
3. 缺少输入/输出内容安全 Guardrails、日志 PII 脱敏与 Milvus 过滤表达式防注入。

## What Changes
- 新增统一 JWT 认证与 RBAC 鉴权依赖（区分 `customer` / `agent` / `kb_operator` / `admin`）。
- 移除 C 端请求体对 `user_id` 的无条件信任，统一从认证主体提取 `current_user.user_id`。
- 在会话访问、中断续跑、退款/工单创建、以及内置/MCP 订单相关工具中强制校验资源归属与 `Idempotency-Key` 幂等键。
- 从 C 端在线 Web 服务中移除 `/api/jobs` 的危险执行路由（或强制仅内网管理员权限且禁用破坏性 `kb-reset`）。
- 新增输入/输出 Guardrails 拦截器、日志 PII 脱敏过滤器及 Milvus `category` 白名单/转义校验。

## Impact
- **Affected Specs**: `auth-and-security`
- **Affected Code**: `app/main.py`, `app/api/*.py`, `app/graph/runtime.py`, `app/tools/engine.py`, `app/kb/milvus_client.py`, `mcp_servers/aftersales_server.py`
