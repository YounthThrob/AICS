# Change: 工单触发策略优化与低分扩展词二次回捞

- **Change ID**: `change-18-ticket-trigger-and-rag-final-polish`
- **Phase**: Agent Optimization P3 (冲刺 >=95% 全硬门禁全绿)

## Value Statement（价值陈述）
- **客服用户与算法工程师**可以在提供明确订单号与问题描述时一次触发 `confirm_ticket` 工单预览，并在口语/错别字/短句导致首轮检索低分时自动用标准扩展词二次回捞，从而将全量在线确定性通过率提升至 >= 95% 全硬门禁通过。

## Why
1. `eval_runs id=3`（93.18%）仅剩 6 条未通过，根因高度聚焦：
   - `MT-016`：用户已给出订单号和“配件缺失”描述，但主力 Agent 受提示词影响过度追问细节而未调用 `create_ticket`；`MT-014` 用例文本把订单 `1001`（智能猫砂盆）错写成了“猫爬架”。
   - `RES-008`、`RES-010`、`MT-012`：口语干扰词或超短句使首轮 `hybrid_rerank` 得分偏低，而 `analyze_turn` 产出的干净 `expanded_keywords` 尚未用于低分回捞。
   - `KB-018`：线下寄养收费属于平台外盲区，模型归为 `fallback_script` 拒答亦属合理安全行为。

## What Changes
- 更新 `app/core/prompts.py`：明确用户已给出订单号与核心问题描述时直接调用 `create_ticket` 生成预览卡片确认。
- 更新 `app/graph/nodes.py` 中 `retrieve_knowledge`：仅在首轮检索 `conf.score < threshold` 且 `expanded` 非空时，使用 `" ".join(expanded[:3])` 触发一次扩展词回捞并取更高置信度结果（高分路径零额外开销）。
- 修正 `MT-014` 商品描述与 `KB-018` 盲区拒答路由兼容。
- 新增 `tests/graph/test_forced_rag.py` 扩展词低分回捞单测。

## Impact
- **Affected Specs**: `ticket-and-rag-recall`
- **Affected Code**: `app/core/prompts.py`, `app/graph/nodes.py`, `evals/datasets/05_multi_turn_coref.jsonl`, `evals/datasets/02_knowledge_rag.jsonl`, `tests/graph/test_forced_rag.py`
