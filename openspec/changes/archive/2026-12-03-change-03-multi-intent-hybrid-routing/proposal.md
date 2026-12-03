# Change: 多意图混合路由、前置调用合并与统一检索口径

- **Change ID**: `change-03-multi-intent-hybrid-routing`
- **Phase**: Phase 2 (P1 核心业务与延迟优化)
- **关联问题**: P1-4, P1-5, P1-2(前置串行)

## Value Statement（价值陈述）
- **C端买家**可以在单条消息中同时表达情绪与多项业务/政策诉求并获得连贯的多轮追问响应，从而一次对话即可解决复合问题并大幅降低首字等待延迟（TTFT）。

## Why
1. **单意图硬路由错配**：当前 `classify_intent` 强制 9 选 1 进互斥分支：`"售后"`（保修/维修）与查退货进度被强绑进退款判定链；`"投诉"` 一刀切回模板堵死“带情绪查物流”；复合问题（查单 + 问运费）只能答一半。
2. **前置串行延迟过高**：进入 `main_agent` 吐字前需串行经过 `resolve_reference` → `classify_intent` → `query_understanding` → `selfcheck` 多达 4 次 LLM 调用。
3. **检索口径分裂与消解失效**：`retrieve_knowledge` 丢弃了 `resolved_query` 改用原话；`retrieve_knowledge`、`query_faq`、`retrieve_policy` 三路各自为战（置信度阈值不同、是否落低置信池不同、退款路甚至无证据闸）。

## What Changes
- 将 `resolve_reference` + `classify_intent` + `query_understanding` 合并为单次结构化节点 `analyze_turn`，输出 `resolved_query`、`intents[]`、`primary_intent`、`high_emotion`、`expanded_keywords`。
- 接入 ch10 本地 ONNX 分类器作为低延迟快路径（高置信纯单一简单意图免调前置 LLM）。
- 重构路由：仅“纯闲聊/纯无业务诉求的极端投诉”走确定性快速出口；拆出独立保修/退货进度工具路径（不再强进 `refund_flow`）；其余按意图标签**并行预取**所需上下文（知识证据、退款订单+规则资格、安抚提示），统一汇入带完整工具集的 `main_agent` 收口。
- 修复 `retrieve_knowledge` 使用 `resolved_query`，并封装统一检索服务 `search_with_gate()`，三路共用四信号置信度闸（0.26）与低置信落池逻辑。

## Impact
- **Affected Specs**: `intent-and-rag`
- **Affected Code**: `app/graph/state.py`, `app/graph/nodes.py`, `app/graph/routing.py`, `app/graph/build.py`, `app/core/intent.py`, `app/core/retrieval.py`, `app/tools/builtin/faq.py`
