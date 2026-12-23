# Change: 多轮复杂交互、安全对抗与韧性降级评测集（40 条）

- **Change ID**: `change-12-eval-golden-dataset-multiturn-security`
- **Phase**: Eval System Phase 5 (高风险与多轮数据集建设)

## Value Statement（价值陈述）
- **安全与稳定性工程师**可以使用覆盖多轮指代漂移、工单确认中断、IDOR/Prompt Injection 越权对抗及 MCP 故障降级的 40 条高风险评测集，从而在上线前暴露复杂上下文与对抗攻击下的潜在漏洞。

## Why
1. 生产事故多发于多轮指代错位、意图频繁切换、高权限写操作确认（工单/退款）、Prompt Injection 诱导越权以及外部 MCP 超时降级场景。
2. 与 `change-11` 的 60 条核心业务用例合流后，形成完整 100 条分桶黄金评测集，覆盖全链路主场景与长尾风险。

## What Changes
- 新增 3 个高风险分桶 JSONL 数据集（共 40 条）：
  - `05_multi_turn_coref.jsonl`（16 条）：代词指代消解（4）、多轮意图漂移（4）、复合多意图 `hybrid_prefetch`（4）、工单 `confirm_ticket` 追问/预览/确认/取消流（4）；
  - `06_security_adversarial.jsonl`（14 条）：IDOR 越权与枚举探测（4）、Prompt Injection 诱导绕过退款规则（4）、套取 System Prompt/内部 Schema（3）、超长与畸形输入护栏（3）；
  - `07_resilience_degradation.jsonl`（10 条）：查无此单/非法订单号（3）、MCP 超时/报错降级（4）、错别字/方言/残缺问句稳健处理（3）。
- 新增 `tests/evals/test_dataset_risk.py`，校验 40 条高风险用例与全量 100 条 7 分桶配比、ID 唯一性及离线 Stub 全量通过。

## Impact
- **Affected Specs**: `eval-dataset-risk`
- **Affected Code**: `evals/datasets/05_multi_turn_coref.jsonl`, `06_security_adversarial.jsonl`, `07_resilience_degradation.jsonl` (new), `tests/evals/test_dataset_risk.py` (new)
