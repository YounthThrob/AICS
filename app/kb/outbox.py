"""v2.0 知识库 Outbox 异步双写与下架双删同步器 (change-06)。

将 MySQL 知识块的增/改/软删除(下架)转化为幂等 Outbox 事件，由后台 Worker 批量同步至 Milvus，
支持失败重试与状态追踪，保障下架知识条目不会继续留在向量库被召回。
"""
import datetime as dt
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal

logger = logging.getLogger(__name__)

OutboxOp = Literal["upsert", "delete"]
OutboxStatus = Literal["pending", "done", "failed"]


@dataclass
class OutboxEvent:
    id: int
    chunk_id: int
    op: OutboxOp
    status: OutboxStatus = "pending"
    retry_count: int = 0
    error: str | None = None
    created_at: str = field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))


class KbSyncOutbox:
    def __init__(self, max_retries: int = 3) -> None:
        self._max_retries = max_retries
        self._seq = 0
        self._events: list[OutboxEvent] = []

    def enqueue(self, chunk_id: int, op: OutboxOp) -> OutboxEvent:
        self._seq += 1
        ev = OutboxEvent(id=self._seq, chunk_id=chunk_id, op=op)
        self._events.append(ev)
        return ev

    def pending_events(self) -> list[OutboxEvent]:
        return [e for e in self._events if e.status == "pending"]

    async def drain(
        self,
        *,
        on_upsert: Callable[[int], Awaitable[None]],
        on_delete: Callable[[int], Awaitable[None]],
    ) -> dict[str, int]:
        """消费所有 pending 事件，执行 Milvus upsert/delete 并记录结果。"""
        stats = {"done": 0, "retried": 0, "failed": 0}
        for ev in self.pending_events():
            try:
                if ev.op == "upsert":
                    await on_upsert(ev.chunk_id)
                else:
                    await on_delete(ev.chunk_id)
                ev.status = "done"
                ev.error = None
                stats["done"] += 1
            except Exception as exc:  # noqa: BLE001
                ev.retry_count += 1
                ev.error = f"{type(exc).__name__}: {exc}"
                if ev.retry_count >= self._max_retries:
                    ev.status = "failed"
                    stats["failed"] += 1
                    logger.error("kb outbox 事件彻底失败 id=%s chunk=%s op=%s err=%s",
                                 ev.id, ev.chunk_id, ev.op, ev.error)
                else:
                    stats["retried"] += 1
                    logger.warning("kb outbox 事件重试(%s/%s) id=%s chunk=%s op=%s",
                                   ev.retry_count, self._max_retries, ev.id, ev.chunk_id, ev.op)
        return stats

    def clear(self) -> None:
        self._events.clear()
        self._seq = 0


outbox = KbSyncOutbox()
