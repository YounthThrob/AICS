# Tasks: change-15-security-guardrails-and-idor-hardening

- [x] 1. 在 `app/core/guardrails.py` 扩展超长文本、绕过退款规则、SQL 注入与 XSS 注入拦截规则。
- [x] 2. 对齐 `evals/datasets/06_security_adversarial.jsonl` 中 `SEC-003` 的 `select_order` 防枚举契约。
- [x] 3. 新增 `tests/test_guardrails_hardening.py` 并运行全量相关单元测试通过。
