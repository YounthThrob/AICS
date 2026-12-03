"""v2.0 滑动窗口速率限制器 (change-04)。

按 user_id 限制每分钟最大请求数，防止异常高频刷接口耗尽上游模型配额。
"""
import time
from collections import deque

from fastapi import HTTPException

from app.config import settings

_WINDOW_SECONDS = 60.0
_buckets: dict[str, deque[float]] = {}


def check_rate_limit(key: str, *, limit: int | None = None) -> None:
    """超过阈值立即抛 HTTP 429 Too Many Requests。"""
    if not settings.rate_limit_enabled:
        return
    max_req = settings.rate_limit_per_minute if limit is None else limit
    if max_req <= 0:
        return
    now = time.monotonic()
    q = _buckets.setdefault(key, deque())
    cutoff = now - _WINDOW_SECONDS
    while q and q[0] <= cutoff:
        q.popleft()
    if len(q) >= max_req:
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
    q.append(now)


def reset_rate_limits() -> None:
    """仅供单测清理状态。"""
    _buckets.clear()
