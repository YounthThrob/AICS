# Spec Delta: rag-confidence-and-recall

## ADDED Requirements

### Requirement: 证据置信度计算对输入顺序免疫
`compute_evidence_confidence(hits)` SHALL 内部按 `rerank_score` 降序排列后再计算 `top1_score`、`margin` 与 `key_clause_hit`，且 `margin` MUST 恒为非负数。

#### Scenario: 乱序 hits 包含高分证据时不出现负 margin 或误判低置信
- **GIVEN** `hits` 列表第一项 `rerank_score=0.16`，第二项 `rerank_score=0.98`
- **WHEN** 调用 `compute_evidence_confidence(hits)`
- **THEN** `signals["top1_score"]` MUST 为 `0.98`，`signals["margin"]` MUST 为 `0.82`，且总分显著高于低置信阈值
