# Design: change-17-rag-confidence-sort-and-short-query

## 1. 置信度计算防御性降序排序（`app/core/confidence.py`）
- 对传入 `hits` 先执行 `ordered = sorted(hits, key=lambda h: float(h.get("rerank_score", 0.0)), reverse=True)`。
- 基于 `ordered` 计算 `top1`、`margin = max(0.0, top1 - top2)`、`valid_count` 及 Top3 `key_clause_hit`，彻底消除负 `margin` 与错取低分 `top1` 的问题。

## 2. 超短句扩展词补全（`app/graph/nodes.py`）
- 在 `retrieve_knowledge` 中：若 `len(query.strip()) <= 6` 且 `expanded` 非空，构造 `search_query = f"{query} {' '.join(expanded[:2])}".strip()` 传给 `retrieval.search_knowledge`，提升 2~6 字短句（如“包邮吗”）的精排得分。
