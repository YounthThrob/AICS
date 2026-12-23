# Tasks: change-18-ticket-trigger-and-rag-final-polish

- [x] 1. 在 `app/core/prompts.py` 明确已提供订单号与核心问题时直接发起 `create_ticket` 预览。
- [x] 2. 在 `app/graph/nodes.py` 实现 `retrieve_knowledge` 低分扩展词二次回捞逻辑。
- [x] 3. 修正 `MT-014` 真实商品描述与 `KB-018` 盲区路由兼容，补充回捞单测并运行 `pytest` 通过。
