# Tasks: change-06-knowledge-flywheel-and-cdc

- [x] 1. 扩展 `FeedbackRequest` 与 `app/api/feedback.py`，实现点踩归因分流，过滤政策不满/工具异常类噪声。
- [x] 2. 在 `app/core/flywheel.py` 实现“全量粗排 Top-K → LLM 精确判重”两阶段查重，以及高频已驳回项自动重开逻辑（含 `repository.reopen_review_item`）。
- [x] 3. 扩展 `ApproveRequest`、`app/api/review.py` 与 `app/core/retrieval.py`：支持真实业务 `category` 与 `is_active`/`effective_from`/`effective_to` 有效期自动过滤。
- [x] 4. 新增 `app/kb/outbox.py` 实现 Outbox 异步双写与下架双删消费器。
- [x] 5. 编写飞轮归因、向量查重、过期过滤与 Outbox 同步测试 `tests/test_flywheel_and_kb_sync.py`。
