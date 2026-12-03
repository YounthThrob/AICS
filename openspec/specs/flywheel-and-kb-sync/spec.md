# Spec: flywheel-and-kb-sync

> 归档自 `2026-12-03-change-06-knowledge-flywheel-and-cdc`

## Requirements

### Requirement: 反馈归因过滤与两阶段向量查重
系统 SHALL 对用户点踩按归因分流，并通过粗排召回 Top-K 后再交 LLM 精确查重，同时支持高频已驳回缺口重开。

#### Scenario: 用户因“对平台政策不满”点踩不污染知识缺口池
- **GIVEN** 用户对一条准确引用了平台规则的回复点了 👎，并选择原因 `policy_dissatisfied`
- **WHEN** 请求到达 `POST /api/feedback`
- **THEN** 系统 MUST 记录体验反馈指标，但 MUST NOT 将该问题写入 `low_confidence_questions` 知识缺口池

#### Scenario: 历史待审项超过 200 条仍能精准查重
- **GIVEN** `review_queue` 中已存在 500 条历史标准问题，其中第 450 条为“新疆包邮门槛是多少”
- **WHEN** 飞轮处理新问题“新疆买多少包邮免邮费”
- **THEN** 系统 MUST 通过粗排召回命中的 Top-10 候选包含第 450 条，并成功归并累加其 `occurrence_count`，不新建重复条目

### Requirement: 知识有效期过滤与 Outbox 强一致同步
系统 SHALL 在检索时自动过滤过期或已下架知识，并通过 Outbox 保障 MySQL 与 Milvus 双写及下架一致性。

#### Scenario: 过期的双十一活动规则不再被召回
- **GIVEN** 知识库中存在一条 `effective_to` 早于当前时间的“双十一价保规则”
- **WHEN** 用户在活动结束后询问“价保怎么算”
- **THEN** 在线检索 MUST 自动过滤该过期 Chunk，仅返回现行有效规则

#### Scenario: 下架知识条目的双删一致性
- **GIVEN** 运营人员在后台下架（软删除）知识条目 `chunk_id=88`
- **WHEN** Outbox 队列入队 `delete(88)` 并执行 `drain`
- **THEN** Outbox Worker MUST 回调 Milvus 删除 `chunk_id=88`，确保下架后在线检索无法再命中该条知识
