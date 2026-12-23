# Spec Delta: eval-dataset-core

## ADDED Requirements

### Requirement: 核心业务分桶黄金评测集（60 条）
系统 SHALL 在 `evals/datasets/` 下提供 60 条覆盖路由闲聊（10）、知识 RAG（18）、工具/MCP（16）与退款流（16）的标准化 JSONL 用例，并具备全局 ID 唯一性与 Schema 合法性保障。

#### Scenario: 加载器校验分桶数量与 ID 唯一性
- **GIVEN** `evals/datasets/` 包含 `01_routing_chitchat` ~ `04_refund_flow` 四个文件
- **WHEN** 调用 `load_datasets()`
- **THEN** 必须成功加载 60 条合法 `EvalCase`，且所有 `case.id` 全局唯一

#### Scenario: 60 条核心业务用例在离线确定性适配器下全部通过
- **GIVEN** 使用 `OfflineStubAdapter` 与 `score_turn`
- **WHEN** 顺序执行全部 60 条核心业务用例（含多轮 Resume）
- **THEN** 60 条用例的确定性轨迹断言 MUST 全部通过（100%）
