# Tasks: change-03-multi-intent-hybrid-routing

- [x] 1. 在 `app/graph/state.py` 扩展 `ConversationState`，新增 `intents: list[str]`、`high_emotion: bool`、`expanded_keywords: list[str]` 字段。
- [x] 2. 新增合并前置节点 `analyze_turn`（集成 ONNX 快路径与单次结构化 LLM 调用），替换原串行的 `resolve_reference → classify_intent`。
- [x] 3. 拆分意图标签：将“退款申请”、“退货进度”、“保修维修”独立分类，更新 `INTENT_TO_ROUTE` 与路由条件边。
- [x] 4. 实现 `prefetch_context` 节点：按多标签并行预取知识证据与退款订单/资格，复合意图下不因单侧证据弱阻断另一侧业务查询。
- [x] 5. 统一 `retrieve_knowledge` 与 `app/tools/builtin/faq.py`（`query_faq`）到同一四信号置信度闸与低置信落池逻辑，并确保使用 `resolved_query`。
- [x] 6. 编写复合意图、带情绪查单、多轮指代知识追问与保修查询测试 `tests/test_multi_intent_routing.py`。
