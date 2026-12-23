# Tasks: change-17-rag-confidence-sort-and-short-query

- [x] 1. 修复 `app/core/confidence.py` 中 `compute_evidence_confidence` 内部先按 `rerank_score` 降序排序。
- [x] 2. 优化 `app/graph/nodes.py` 中 `retrieve_knowledge` 对超短问句（`<= 6` 字）拼接前 2 个扩展词。
- [x] 3. 对齐 `evals/datasets/02_knowledge_rag.jsonl` 中 `KB-001` 与 `KB-010`，在 `tests/core/test_confidence.py` 补充乱序回归单测并全部通过。
