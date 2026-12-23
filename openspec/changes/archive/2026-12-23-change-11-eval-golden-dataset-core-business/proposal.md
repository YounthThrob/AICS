# Change: 核心业务分桶黄金评测集（60 条）

- **Change ID**: `change-11-eval-golden-dataset-core-business`
- **Phase**: Eval System Phase 4 (核心业务数据集建设)

## Value Statement（价值陈述）
- **客服业务负责人与算法工程师**可以使用覆盖路由闲聊、RAG 政策知识、工具/MCP 链式调用及确定性退款流的 60 条标准化黄金评测集，从而系统性回归验证高频客服主链路的能力边界。

## Why
1. 现有验收脚本（`eval_ch05/06/08`）仅覆盖 3~5 条冒烟用例，样本稀疏且分散，无法发现改 Prompt 或换模型后的长尾回归。
2. 需要按业务分桶沉淀标准化 JSONL 数据集，与演示订单（`1001`/`2002`）、`data/kb/*.md` 政策及 `refund_rules` 确定性状态机严格对齐。

## What Changes
- 新增 `evals/datasets/` 目录与加载模块 `evals/dataset_loader.py`（按目录加载 JSONL，支持按 `bucket`、`tag`、`case_id` 过滤并校验 ID 唯一性）。
- 新增 4 个核心业务分桶 JSONL 数据集（共 60 条）：
  - `01_routing_chitchat.jsonl`（10 条）：寒暄/致谢/告别、纯投诉、越界闲聊；
  - `02_knowledge_rag.jsonl`（18 条）：退换货/运费险、发货/运费/开票、会员/积分/价保/满减、商品规格、跨文档问答、知识盲区拒答；
  - `03_tools_mcp.jsonl`（16 条）：单步查单、链式查物流、查商品库存价格、售后保修、退货进度；
  - `04_refund_flow.jsonl`（16 条）：带单号合规退款、缺单号触发 `select_order` + Resume、待付款/已退款/不可退/超 7 天确定性拒退边界、部分退款/质量问题转人工。
- 新增 `tests/evals/test_dataset_core.py`，校验 60 条用例的 Schema、ID 唯一性、分桶数量及离线适配器全量通过。

## Impact
- **Affected Specs**: `eval-dataset-core`
- **Affected Code**: `evals/dataset_loader.py` (new), `evals/datasets/01_routing_chitchat.jsonl` ~ `04_refund_flow.jsonl` (new), `tests/evals/test_dataset_core.py` (new)
