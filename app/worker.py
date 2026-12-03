"""v2.0 独立异步 Worker 任务队列与防抖调度器 (change-07)。

将滚动摘要、数据飞轮批处理、Outbox 同步等后台任务从在线 Web 请求进程解耦；
提供带去重防抖键（dedup_key）的队列抽象，并支持独立进程启动：`python -m app.worker`。
"""
import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class WorkerJob:
    name: str
    dedup_key: str | None
    kwargs: dict[str, Any] = field(default_factory=dict)


class AsyncWorkerQueue:
    """轻量异步任务队列（支持按 dedup_key 防抖，生产可对接 Redis/ARQ）。"""

    def __init__(self) -> None:
        self._handlers: dict[str, Callable[..., Awaitable[Any]]] = {}
        self._queue: list[WorkerJob] = []
        self._inflight_keys: set[str] = set()
        self._lock = asyncio.Lock()

    def register(self, name: str, fn: Callable[..., Awaitable[Any]]) -> None:
        self._handlers[name] = fn

    async def enqueue(self, name: str, *, dedup_key: str | None = None, **kwargs: Any) -> bool:
        """入队任务；若相同 dedup_key 已在队列或执行中，则返回 False 防止重复调度。"""
        if name not in self._handlers:
            raise KeyError(f"未注册的 Worker 任务: {name}")
        async with self._lock:
            if dedup_key and dedup_key in self._inflight_keys:
                logger.info("worker 防抖跳过重复任务 name=%s key=%s", name, dedup_key)
                return False
            if dedup_key:
                self._inflight_keys.add(dedup_key)
            self._queue.append(WorkerJob(name=name, dedup_key=dedup_key, kwargs=kwargs))
            return True

    async def process_one(self) -> bool:
        async with self._lock:
            if not self._queue:
                return False
            job = self._queue.pop(0)
        handler = self._handlers[job.name]
        try:
            await handler(**job.kwargs)
        except Exception:
            logger.exception("worker 任务执行失败 name=%s kwargs=%s", job.name, job.kwargs)
            raise
        finally:
            if job.dedup_key:
                async with self._lock:
                    self._inflight_keys.discard(job.dedup_key)
        return True

    async def drain(self) -> int:
        done = 0
        while await self.process_one():
            done += 1
        return done

    def clear(self) -> None:
        self._queue.clear()
        self._inflight_keys.clear()


worker_queue = AsyncWorkerQueue()


def register_default_tasks() -> None:
    from app.core import flywheel, summarizer

    worker_queue.register("summarize_conversation", summarizer.run_summary)
    worker_queue.register("process_flywheel", flywheel.process_pending)


async def _run_worker_loop(poll_interval: float = 1.0) -> None:
    register_default_tasks()
    logger.info("MewHelp Worker 进程已启动")
    while True:
        try:
            processed = await worker_queue.drain()
            if not processed:
                await asyncio.sleep(poll_interval)
        except asyncio.CancelledError:
            logger.info("MewHelp Worker 正在优雅退出")
            break
        except Exception:
            await asyncio.sleep(poll_interval)


if __name__ == "__main__":
    asyncio.run(_run_worker_loop())
