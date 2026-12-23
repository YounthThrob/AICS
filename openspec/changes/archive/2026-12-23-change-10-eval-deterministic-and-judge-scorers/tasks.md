# Tasks: change-10-eval-deterministic-and-judge-scorers

- [x] 1. 新增 `evals/scorers.py`，实现 `score_turn` 确定性轨迹评分器与 `LLMJudgeScorer` 结构化裁判（含重试与离线跳过）。
- [x] 2. 新增 `tests/evals/test_scorers.py`，覆盖路由、工具顺序、中断、文本红线、SLO 超限与 LLM Judge 通过/拒判/重试单测，并运行 `pytest` 全部通过。
