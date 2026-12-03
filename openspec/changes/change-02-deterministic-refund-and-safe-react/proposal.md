# Change: 确定性退款规则引擎与 ReAct 触顶安全收口

- **Change ID**: `change-02-deterministic-refund-and-safe-react`
- **Phase**: Phase 1 (P0 资损防线与状态机安全)
- **关联问题**: P0-3, P0-4

## Value Statement（价值陈述）
- **C端买家**可以在发起退款或触发多步复杂查询时获得基于确定性业务规则的准确资格判定与安全兜底回复，从而避免因模型软判定导致的误放行/误拒以及步数触顶引发的会话永久损坏。

## Why
1. **退款资格软判定风险**：当前 `fetch_order` 仅拉取基础订单字段（缺失 `signed_at`、退货属性与当前日期），直接交由 LLM 阅读 RAG 文本自行决定能否退款，存在算错签收天数、遗漏不可退条件导致资损或误拒的严重风险；同时订单号正则 `(?<!\d)(\d{4,})(?!\d)` 会把年份（如 `2026`）或商品型号误抓为订单号。
2. **ReAct 步数触顶导致会话损坏**：当 `steps >= max_agent_steps` 且模型返回了 `tool_calls` 时，图直接路由到 `stop → log → END`，导致 Checkpointer 写入一条没有对应 `ToolMessage` 的孤立 `AIMessage(tool_calls)`，用户下一轮续聊时 OpenAI 协议直接报 `400 Bad Request`，整个会话永久损坏。

## What Changes
- 新增确定性退款资格校验服务 `app/core/refund_rules.py`（规则归代码，解释归模型），补全订单快照中的 `signed_at`、`returnable`、`refund_status` 字段并计算精确可退资格、原因码与可退金额。
- 在 `submit_refund` 拦截与 `/api/actions/create-refund` 落库前均强制调用该规则引擎作为硬闸门。
- 改进订单号提取逻辑：优先匹配带前缀或命中用户订单列表的订单号，过滤年份（如 `2020-2030`）等非订单数字干扰。
- 在 LangGraph 中新增 `agent_limit_fallback` 收口节点：当 ReAct 达到 `max_agent_steps` 且末尾存在未执行 `tool_calls` 时，补齐说明性 `ToolMessage` 并生成一次无工具绑定的最终总结回复或确定性兜底回复，保证消息序列始终符合协议规范。

## Impact
- **Affected Specs**: `refund-and-react`
- **Affected Code**: `app/core/refund_rules.py` (new), `app/tools/business.py`, `app/graph/nodes.py`, `app/graph/routing.py`, `app/graph/build.py`, `app/api/actions.py`
