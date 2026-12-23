# Tasks: change-11-eval-golden-dataset-core-business

- [x] 1. 新增 `evals/dataset_loader.py`，实现分桶 JSONL 加载、过滤与 ID 唯一性校验。
- [x] 2. 编写 4 个核心业务分桶 JSONL 数据集（`01_routing_chitchat` 10 条、`02_knowledge_rag` 18 条、`03_tools_mcp` 16 条、`04_refund_flow` 16 条，合计 60 条）。
- [x] 3. 新增 `tests/evals/test_dataset_core.py`，验证 60 条用例 Schema、配比、ID 唯一性及离线 Stub 全量通过。
