# Design: change-18-ticket-trigger-and-rag-final-polish

## 1. 低分扩展词二次回捞（`app/graph/nodes.py`）
- 首轮仍按 `search_query` 检索并计算 `conf = compute_evidence_confidence(hits)`。
- 仅当 `conf.score < settings.evidence_confidence_threshold` 且 `expanded` 非空时，用 `kw_query = " ".join(expanded[:3])` 再检索一次，计算 `conf2`；若 `conf2.score > conf.score`，则采纳回捞结果。
- 优势：正常高分查询零延迟增加；口语/带干扰实体/超短句可捞回真实条款；真正知识盲区（如火星关税）二次回捞依然低分照常拒答。

## 2. 工单触发指令明确化（`app/core/prompts.py`）
- 当用户明确要求建工单且已提供订单号与核心问题描述（如破损、少件、配件缺失、故障等）时，直接调用 `create_ticket` 生成预览卡片交给用户确认；仅当完全缺失问题描述时才追问。
