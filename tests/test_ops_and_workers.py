"""v2.0 change-07 独立异步 Worker、健康探针与结构化追踪日志规格测试。

严格对照 openspec/changes/change-07-production-ops-and-worker-isolation/specs/ops-and-workers/spec.md。
"""
import json
import logging
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import health
from app.core.logging_utils import JsonLogFormatter, RequestIDMiddleware, request_id_var
from app.worker import AsyncWorkerQueue


@pytest.mark.asyncio
async def test_worker_queue_deduplicates_inflight_jobs():
    """Scenario: 相同 dedup_key 防抖不重复入队，消费完毕后允许再次入队"""
    q = AsyncWorkerQueue()
    executed = []

    async def fake_summary(conversation_id: int):
        executed.append(conversation_id)

    q.register("summarize_conversation", fake_summary)
    assert await q.enqueue("summarize_conversation", dedup_key="summary:500", conversation_id=500) is True
    assert await q.enqueue("summarize_conversation", dedup_key="summary:500", conversation_id=500) is False

    count = await q.drain()
    assert count == 1
    assert executed == [500]

    # 执行完毕释放 dedup_key，后续可重新入队
    assert await q.enqueue("summarize_conversation", dedup_key="summary:500", conversation_id=500) is True


def test_healthz_and_readyz_probes(monkeypatch):
    """Scenario: 核心依赖不可用时 /readyz 返回 503，/healthz 仍返回 200；依赖恢复后 /readyz 返回 200"""
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.include_router(health.router)
    client = TestClient(app)

    # 1. 依赖异常 -> readyz 503, healthz 200
    monkeypatch.setattr(health, "_check_mysql", AsyncMock(return_value=(False, "ConnectionRefusedError")))
    monkeypatch.setattr(health, "_check_graph", AsyncMock(return_value=(True, "ok")))

    r_live = client.get("/healthz", headers={"X-Request-ID": "req-abc-123"})
    assert r_live.status_code == 200
    assert r_live.headers["X-Request-ID"] == "req-abc-123"

    r_degraded = client.get("/readyz")
    assert r_degraded.status_code == 503
    assert r_degraded.json()["checks"]["mysql"]["ok"] is False

    # 2. 依赖全部正常 -> readyz 200
    monkeypatch.setattr(health, "_check_mysql", AsyncMock(return_value=(True, "ok")))
    r_ready = client.get("/readyz")
    assert r_ready.status_code == 200
    assert r_ready.json()["status"] == "ready"


def test_json_log_formatter_includes_request_id():
    """Scenario: 单次请求全链路 JSON 日志携带统一 request_id"""
    fmt = JsonLogFormatter()
    token = request_id_var.set("req-abc-123")
    try:
        rec = logging.LogRecord(
            name="app.test", level=logging.INFO, pathname="", lineno=1,
            msg="处理完成 conv=%s", args=(42,), exc_info=None,
        )
        raw = fmt.format(rec)
    finally:
        request_id_var.reset(token)

    parsed = json.loads(raw)
    assert parsed["request_id"] == "req-abc-123"
    assert parsed["level"] == "INFO"
    assert parsed["msg"] == "处理完成 conv=42"
