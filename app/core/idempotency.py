"""v2.0 写操作幂等存储 (change-01)。

默认提供进程内带 TTL 的轻量实现，后续 change-04 可无缝替换为 Redis 后端。
"""
import asyncio
import time
from typing import Any

_DEFAULT_TTL = 86400  # 24 小时


class IdempotencyStore:
    def __init__(self, ttl_seconds: int = _DEFAULT_TTL) -> None:
        self._ttl = ttl_seconds
        self._data: dict[str, tuple[float, Any]] = {}
        self._lock = asyncio.Lock()

    def _prune_unlocked(self, now: float) -> None:
        expired = [k for k, (exp, _) in self._data.items() if exp <= now]
        for k in expired:
            self._data.pop(k, None)

    async def get(self, key: str) -> Any | None:
        async with self._lock:
            now = time.monotonic()
            item = self._data.get(key)
            if item is None:
                return None
            exp, val = item
            if exp <= now:
                self._data.pop(key, None)
                return None
            return val

    async def set(self, key: str, value: Any) -> None:
        async with self._lock:
            now = time.monotonic()
            self._prune_unlocked(now)
            self._data[key] = (now + self._ttl, value)

    async def clear(self) -> None:
        async with self._lock:
            self._data.clear()


store = IdempotencyStore()


def make_key(user_id: str, endpoint: str, idempotency_key: str) -> str:
    return f"{endpoint}:{user_id}:{idempotency_key.strip()}"
