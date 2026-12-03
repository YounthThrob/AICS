# Change: 高质量数据飞轮、知识有效期管理与 Outbox/CDC 同步

- **Change ID**: `change-06-knowledge-flywheel-and-cdc`
- **Phase**: Phase 3 (P2 知识运营闭环与数据一致性)
- **关联问题**: P2-2, P2-3

## Value Statement（价值陈述）
- **知识库运营人员**可以通过带反馈归因、向量查重、生效期管理与异步同步的知识飞轮系统维护高质量 FAQ，从而避免无效点踩噪声污染队列并确保知识上下架与向量库强一致。

## Why
1. **点踩无归因污染知识池**：当前所有 👎 不分原因全部进入 `low_confidence_questions`，把对平台政策不满、物流慢、意图分流错等大量非知识缺口塞进了运营审核队列。
2. **飞轮查重与流转不可扩展**：查重硬截断 200 条直接塞 Prompt，历史条目增长后必然重复建单且 Token 暴涨；驳回后永久不复活会吞掉大促新爆发的高频问题；审过写回写死 `category="飞轮沉淀"` 影响品类检索。
3. **双写弱一致与无有效期**：MySQL 与 Milvus 双写无事务/对账补偿、缺下架双删、每次向量化全局 `flush()` 伤性能；知识无生效/过期时间导致过期活动规则被误召回。

## What Changes
- 反馈接口新增点踩归因枚举（`missing_knowledge | bad_answer | policy_dissatisfied | tool_error`），仅 `missing_knowledge` 与 `bad_answer` 进入知识缺口飞轮，其余入体验分析表。
- 飞轮查重升级为两阶段：先通过向量检索召回 Top-10 相似历史审核项，再交 LLM 精确判重；支持已驳回项在窗口内新增频次超过阈值（如 ≥ 10）时自动重开为 `待审`。
- 知识库 Chunk 支持运营指定真实业务 `category` 及 `effective_from / effective_to` 生效期字段，在线检索自动过滤已过期或已下架（`is_active=false`）条款。
- MySQL → Milvus 双写升级为 Outbox 事件表驱动的异步同步 + 删除/下架双删 + 定时对账巡检，取消单次写回同步全局 `flush()`。

## Impact
- **Affected Specs**: `flywheel-and-kb-sync`
- **Affected Code**: `app/api/feedback.py`, `app/api/review.py`, `app/core/flywheel.py`, `app/kb/dualwrite.py`, `app/kb/milvus_client.py`, `app/db/models.py`, `app/db/repository.py`
