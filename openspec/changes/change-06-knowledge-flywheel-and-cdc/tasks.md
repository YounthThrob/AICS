# Tasks: change-06-knowledge-flywheel-and-cdc

- [ ] 1. 扩展 `FeedbackRequest` 与 `app/api/feedback.py`，实现点踩归因分流，过滤政策不满/工具异常类噪声。
- [ ] 2. 在 `app/core/flywheel.py` 实现“向量召回 Top-10 → LLM 精确判重”两阶段查重，以及高频已驳回项自动重开逻辑。
- [ ] 3. 扩展 `knowledge_chunks` 模型、Milvus Schema 与 `ApproveRequest`：支持真实业务 `category`、`is_active`、`effective_from`/`effective_to`，在线检索自动过滤失效与下架条款。
- [ ] 4. 新增 `kb_sync_outbox` 表与事务写入逻辑，改造 `app/kb/dualwrite.py` 与 `app/api/review.py` 走 Outbox 异步同步（含删除/下架双删）并编写对账巡检脚本。
- [ ] 5. 编写飞轮归因、向量查重、过期过滤与 Outbox 同步测试 `tests/test_flywheel_and_kb_sync.py`。
