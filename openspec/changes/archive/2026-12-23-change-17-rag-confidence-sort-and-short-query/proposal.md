# Change: P2 置信度排序缺陷修复与超短句 RAG 召回优化

- **Change ID**: `change-17-rag-confidence-sort-and-short-query`
- **Phase**: Agent Optimization P2 (RAG 置信度与短句召回修复)

## Value Statement（价值陈述）
- **客服用户与算法工程师**可以在任意检索返回顺序及超短口语查询下获得准确的证据置信度判定，从而消除高分证据因未降序排列被误算为负 `margin` 导致的误拒答，并提升超短问句的检索召回率。

## Why
1. 在线实测 `eval_runs id=2` 的 `trace` 日志暴露出 `app/core/confidence.py` 的真实排序缺陷：当 `hits` 未严格按 `rerank_score` 降序传入时，`compute_evidence_confidence` 直接取 `scores[0]` 作为 `top1` 导致 `RES-009` 出现 `top1_score=0.168, valid_count=1, margin=-0.8296`（实际第二条得分高达 `0.998`），高分证据被误判为低置信拒答。
2. 超短问句（如 `RES-010`“包邮吗”，仅 3 字）直接送入向量与重排模型时信息量不足导致精排得分偏低。
3. `KB-001`（中文“七天无理由”与“7 天无理由”字面差异）与 `KB-010`（原题追问知识库未收录的“秒杀价保”被 `self_check` 如实拒答）需同步对齐知识库事实。

## What Changes
- 修复 `app/core/confidence.py`：`compute_evidence_confidence` 内部先按 `rerank_score` 降序排序后再计算 `top1`、`margin` 与 Top3 `key_clause_hit`，确保 `margin >= 0`。
- 优化 `app/graph/nodes.py` 中 `retrieve_knowledge`：当检索 `query` 过短（`len(query) <= 6`）且存在 `expanded` 扩展词时，拼接前 2 个扩展词参与向量检索与重排。
- 校准 `evals/datasets/02_knowledge_rag.jsonl` 中 `KB-001` 与 `KB-010`。
- 在 `tests/core/test_confidence.py` 补充乱序 `hits` 回归单测。

## Impact
- **Affected Specs**: `rag-confidence-and-recall`
- **Affected Code**: `app/core/confidence.py`, `app/graph/nodes.py`, `evals/datasets/02_knowledge_rag.jsonl`, `tests/core/test_confidence.py`
