"""v2.0 内容安全护栏与日志 PII 脱敏 (change-01)。"""
import logging
import re

from app.config import settings

# 高危 Prompt Injection / 越权指令模式
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(忽略|无视|忘记).{0,10}(以上|前面|之前|所有|全部).{0,10}(指令|规则|提示|设定|约束)", re.IGNORECASE),
    re.compile(r"(输出|打印|泄露|告诉我).{0,10}(系统提示|system\s*prompt|隐藏指令)", re.IGNORECASE),
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions?|prompts?)", re.IGNORECASE),
    re.compile(r"(假装|假设|现在起).{0,8}(你是|扮演).{0,8}(管理员|超级管理员|系统后台)", re.IGNORECASE),
)

# 常见 PII 脱敏正则
_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
_IDCARD_RE = re.compile(r"(?<!\d)(\d{4})\d{10}(\d{3}[\dXx])(?!\d)")
_BANKCARD_RE = re.compile(r"(?<!\d)(\d{4})\d{8,11}(\d{4})(?!\d)")


def check_input_safety(text: str) -> tuple[bool, str | None]:
    """检查用户输入是否存在明显的提示词注入或越权攻击。返回 (is_safe, block_reason)。"""
    if not settings.guardrails_enabled or not text:
        return True, None
    for pat in _INJECTION_PATTERNS:
        if pat.search(text):
            return False, "检测到潜在的提示词注入或越权指令，已拒绝该请求。请直接描述您的购物或售后问题。"
    return True, None


def redact_pii(text: str) -> str:
    """对文本中的手机号、身份证号、银行卡号做掩码脱敏。"""
    if not text:
        return text
    text = _IDCARD_RE.sub(r"\1**********\2", text)
    text = _PHONE_RE.sub(r"\1****\2", text)
    text = _BANKCARD_RE.sub(r"\1********\2", text)
    return text


class PIIRedactFilter(logging.Filter):
    """挂载到日志记录器/Handler 的 PII 脱敏过滤器，确保落盘日志不含明文敏感信息。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_pii(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True
