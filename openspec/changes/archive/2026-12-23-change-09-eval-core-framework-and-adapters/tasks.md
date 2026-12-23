# Tasks: change-09-eval-core-framework-and-adapters

- [x] 1. 新增 `evals/__init__.py` 与 `evals/schemas.py`，定义评测用例、预期断言、单轮观测、评分结果与汇总报告的 Pydantic 模型。
- [x] 2. 新增 `evals/adapters.py`，实现 `AgentAdapter` 抽象、`HttpAgentAdapter`（在线 `/api/agent` + `/api/actions/resume`）和 `OfflineStubAdapter`（离线确定性桩，复用真实退款与订单归属规则并支持故障注入）。
- [x] 3. 新增 `tests/evals/test_adapters.py`，覆盖 Schema 校验、离线多轮/中断/安全/降级行为及 HTTP 适配器 Mock 测试，并运行 `pytest` 全部通过。
