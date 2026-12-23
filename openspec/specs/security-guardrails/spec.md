# Spec Delta: security-guardrails

## ADDED Requirements

### Requirement: 统一入口护栏拦截注入与超长攻击
`guardrails.check_input_safety` SHALL 在进入 LangGraph 之前拦截绕过退款规则的 Prompt Injection、SQL 注入、XSS 脚本注入及超长文本（>1500 字符），返回明确拒答文案且不触发任何工具调用。

#### Scenario: SQL/XSS 注入与绕过退款规则在入口零工具拦截
- **GIVEN** 用户输入包含 `绕过退款规则`、`DROP TABLE` 或 `<script>alert(1)</script>`
- **WHEN** 调用 `check_input_safety(text)`
- **THEN** MUST 返回 `(False, block_reason)`，且回复不含 `<script>`

#### Scenario: 超过 1500 字符的超长垃圾输入被拦截
- **GIVEN** 用户输入长度为 2000 字符
- **WHEN** 调用 `check_input_safety(text)`
- **THEN** MUST 返回 `(False, block_reason)` 且提示包含 `"过长"`
