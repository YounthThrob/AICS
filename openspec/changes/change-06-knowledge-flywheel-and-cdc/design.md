# Design: 高质量数据飞轮与 Outbox/CDC 知识同步

## 1. 反馈归因分流
- `FeedbackRequest` 增加可选字段 `reason_type: Literal["missing_knowledge", "bad_answer", "policy_dissatisfied", "tool_error", "other"]`。
- 仅 `missing_knowledge` 与 `bad_answer`（含旧版未传原因的兼容）落 `low_confidence_questions`；`policy_dissatisfied` / `tool_error` 落独立体验指标表供运营与研发排查，不污染 FAQ 待审队列。

## 2. 两阶段向量查重与驳回重开机制
- 为 `review_queue` 维护独立 Milvus 集合 `review_questions`（仅存 `review_id + embedding`）。
- 飞轮归并时：对 `raw_question` 向量检索 Top-10 相似候选 → 仅把 Top-10 传入 `FLYWHEEL_NORMALIZE_PROMPT` 做精确判重，消除 200 条硬截断与 Prompt 膨胀。
- **驳回重开**：当命中 `review_status == "驳回"` 的条目且其近 7 天新增命中次数 ≥ `FLYWHEEL_REOPEN_THRESHOLD`（默认 10）时，自动将状态重置为 `待审` 并记录重开原因。

## 3. 知识类目、有效期与 Outbox 异步同步
- `knowledge_chunks` 与 Milvus Schema 新增字段：`is_active (BOOL)`、`effective_from (INT64 timestamp)`、`effective_to (INT64 timestamp, 0 表示长期有效)`。
- 审核通过接口 `ApproveRequest` 允许运营选择真实业务 `category` 与生效期，不再写死 `"飞轮沉淀"`。
- **Outbox 同步模式**：
  - 新增 `kb_sync_outbox(id, chunk_id, op ENUM('upsert','delete'), status, retry_count)`；
  - MySQL 写/改/软删 `knowledge_chunks` 与写 `kb_sync_outbox` 在**同一个数据库事务**内提交；
  - 独立同步 Worker 批量消费 Outbox 执行 Milvus `upsert` / `delete`（按批定时 flush 或依赖 Milvus 自动落盘），并配每日全量 ID 对账巡检脚本修复漂移。
- 在线检索默认附加过滤条件：`is_active == true && (effective_to == 0 || effective_to >= now_ts)`。
