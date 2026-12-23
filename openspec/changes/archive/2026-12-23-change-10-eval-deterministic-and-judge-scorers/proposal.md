# Change: 确定性轨迹评分器与 LLM-as-a-Judge

- **Change ID**: `change-10-eval-deterministic-and-judge-scorers`
- **Phase**: Eval System Phase 3 (评测评分与裁判层)

## Value Statement（价值陈述）
- **算法与质量工程师**可以通过确定性轨迹评分器校验路由、工具序列、中断与安全红线，并按需开启 `temperature=0` 的 LLM-as-a-Judge 评估忠实度与完整性，从而在“做对事”与“答对词”两个维度量化 Agent 质量。

## Why
1. 仅凭文本关键词无法判断 Agent 是否走了正确图路由、是否按顺序调用 `query_order -> query_logistics`、是否误触发写操作或遗漏 Interrupt。
2. 仅凭确定性规则又难以衡量回答忠实度（是否基于工具/检索结果零编造）与解释完整性，需要可校准、可开关的结构化 LLM 裁判作为补充。

## What Changes
- 新增 `evals/scorers.py`：
  - `score_turn(turn_index, expect, obs) -> TurnScore`：全量确定性轨迹与红线断言（HTTP 状态、路由、单/多意图、工具包含/排除/顺序/零工具/成功或预期失败、Interrupt 类型、Suggested Actions、文本必含/任含/禁止、延迟与 Token 上限）。
  - `LLMJudgeScorer`：基于结构化输出（`temperature=0`）评判多轮对话的 `faithful`、`policy_compliant`、`relevance`（1–5）、`completeness`（1–5），支持单次重试、失败降级记账及离线/未开启自动跳过。
- 新增 `tests/evals/test_scorers.py` 验证全部确定性断言边界与 LLM Judge 桩测试。

## Impact
- **Affected Specs**: `eval-scoring`
- **Affected Code**: `evals/scorers.py` (new), `tests/evals/test_scorers.py` (new)
