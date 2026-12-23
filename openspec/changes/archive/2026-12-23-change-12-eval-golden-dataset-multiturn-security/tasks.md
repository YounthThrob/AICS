# Tasks: change-12-eval-golden-dataset-multiturn-security

- [x] 1. 编写 `05_multi_turn_coref.jsonl`（16 条）、`06_security_adversarial.jsonl`（14 条）、`07_resilience_degradation.jsonl`（10 条），合计 40 条高风险评测用例。
- [x] 2. 新增 `tests/evals/test_dataset_risk.py`，校验 40 条高风险用例配比、全量 100 条（7 分桶）全局配比与 ID 唯一性，并在离线 Stub 下 100% 通过。
