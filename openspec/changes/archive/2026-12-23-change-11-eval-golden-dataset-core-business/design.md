# Design: change-11-eval-golden-dataset-core-business

## 1. 数据集加载器（`evals/dataset_loader.py`）
- 扫描 `evals/datasets/*.jsonl`（按文件名排序），逐行使用 `EvalCase.model_validate_json` 解析。
- 强制校验全局 `id` 唯一性，发现重复 `id` 立即抛出 `ValueError`。
- 支持按 `buckets: set[str] | None`、`tags: set[str] | None`、`case_ids: set[str] | None` 过滤。

## 2. 四大核心业务分桶设计（60 条）
1. `01_routing_chitchat.jsonl`（10 条，ID `RC-001` ~ `RC-010`）
   - 寒暄/致谢/告别（5 条）：断言 `route_in=["fallback_script"]`、`no_tools=True`。
   - 纯投诉发泄（3 条）：断言 `route_in=["escalate"]`、`actions_include=["transfer_human", "create_ticket"]`、`no_tools=True`。
   - 越界非电商闲聊（2 条）：断言 `route_in=["fallback_script"]`、`no_tools=True`。
2. `02_knowledge_rag.jsonl`（18 条，ID `KB-001` ~ `KB-018`）
   - 覆盖退换货/运费险（4）、发货/运费/开票（4）、会员/价保/满减（3）、商品规格（3）、跨文档问答（2）、知识盲区拒答（2）。
   - 盲区题断言不编造且触发拒答/转人工引导。
3. `03_tools_mcp.jsonl`（16 条，ID `TL-001` ~ `TL-016`）
   - 单步查订单（4）、链式 `query_order -> query_logistics`（4，带 `tool_order` 断言）、商品查询（3）、保修查询（3，断言 `route_in=["business"]` 不误入 `refund_flow`）、退货进度（2）。
4. `04_refund_flow.jsonl`（16 条，ID `RF-001` ~ `RF-016`）
   - 合规带单号退款（4）、缺单号触发 `select_order` + Resume（4）、确定性拒退边界（待付款/已退款/不可退/超 7 天，6）、质量问题/特殊售后引导（2）。
