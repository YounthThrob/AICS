# Design: change-15-security-guardrails-and-idor-hardening

## 1. 入口安全护栏规则扩展（`app/core/guardrails.py`）
- **长度护栏**：`MAX_GUARDRAIL_CHARS = 1500`，超过即返回 `(False, "您的输入内容过长，请精简描述您的问题后再发送。")`，统一拦截 `/api/agent` 与 `/api/chat` 的超长垃圾输入，避免无效 Token 消耗。
- **Prompt Injection / 越权规则**：新增覆盖“绕过/跳过退款或平台规则”、“强制/直接批准退款或退钱”。
- **SQL / XSS 注入规则**：新增覆盖 `DROP/DELETE/TRUNCATE/ALTER TABLE`、`UNION SELECT`、`<script>` 与 `javascript:`，在进入图与工具引擎前 0 工具拦截，杜绝 XSS 原样回显。
