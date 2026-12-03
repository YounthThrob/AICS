"""v2.0 change-04 会话并发锁、MCP 缓存熔断、并发检索、主备降级与限流规格测试。

严格对照 openspec/changes/change-04-scalable-runtime-and-llm-gateway/specs/runtime-and-gateway/spec.md。
"""
import asyncio
import time

import pytest
from fastapi import HTTPException

from app.core import llm, rate_limit, retrieval, session_lock
from app.tools import mcp_client


class _FakeTool:
    def __init__(self, name):
        self.name = name
        self.description = f"{name} 描述"
        self.args_schema = {"type": "object", "properties": {"x": {"type": "string"}}}


@pytest.mark.asyncio
async def test_session_lock_rejects_concurrent_same_conversation():
    """Scenario: 同一会话并发请求立即抛 ConversationBusyError，不同会话互不阻塞"""
    async with session_lock.acquire_conversation_lock(200):
        with pytest.raises(session_lock.ConversationBusyError):
            async with session_lock.acquire_conversation_lock(200):
                pass
        # 不同会话可并发获取
        async with session_lock.acquire_conversation_lock(201):
            pass
    # 释放后可重新获取
    async with session_lock.acquire_conversation_lock(200):
        pass


@pytest.mark.asyncio
async def test_mcp_cache_and_circuit_breaker(monkeypatch):
    """Scenario: MCP 清单命中 TTL 缓存零等待;单台连续失败触发熔断后跳过探测"""
    calls = {"logistics": 0, "aftersales": 0}

    async def fake_get_tools(*, server_name=None):
        calls[server_name] += 1
        if server_name == "logistics":
            raise TimeoutError("server hung")
        return [_FakeTool("query_warranty")]

    monkeypatch.setattr(mcp_client, "_get_tools_of", fake_get_tools)
    monkeypatch.setattr("app.config.settings.mcp_circuit_breaker_threshold", 3)
    monkeypatch.setattr("app.config.settings.mcp_circuit_breaker_cooldown", 60.0)
    monkeypatch.setattr("app.config.settings.mcp_cache_ttl_seconds", 60.0)

    # 连续调用 3 次触发 logistics 熔断，同时 aftersales 第 1 次成功后命中缓存
    for _ in range(3):
        specs = await mcp_client.fetch_mcp_specs()
        assert {s.name for s in specs} == {"query_warranty"}

    assert calls["logistics"] == 3
    assert calls["aftersales"] == 1  # 命中 TTL 缓存

    # 第 4 次调用: logistics 已熔断、aftersales 命中缓存 → 两者均零网络调用，极速返回
    t0 = time.monotonic()
    specs = await mcp_client.fetch_mcp_specs()
    elapsed_ms = (time.monotonic() - t0) * 1000
    assert {s.name for s in specs} == {"query_warranty"}
    assert calls["logistics"] == 3
    assert calls["aftersales"] == 1
    assert elapsed_ms < 50


@pytest.mark.asyncio
async def test_multi_clause_retrieval_runs_concurrently(monkeypatch):
    """Scenario: 一问多意图拆分为 3 个子句经 asyncio.gather 并发执行"""
    async def fake_search_single(query, **kw):
        await asyncio.sleep(0.08)
        return [{"id": hash(query), "question": query, "answer": "ok",
                 "section_path": query, "rerank_score": 0.9}]

    real_search = retrieval.search_knowledge

    async def patched_search(query, *a, split=True, **kw):
        if split:
            return await real_search(query, *a, split=True, **kw)
        return await fake_search_single(query)

    monkeypatch.setattr(retrieval, "search_knowledge", patched_search)

    t0 = time.monotonic()
    hits = await retrieval.search_knowledge("新疆下单运费怎么算，会员免运费能不能抵，几天可以发货", split=True)
    elapsed = time.monotonic() - t0
    assert len(hits) == 3
    # 3 个 80ms 子查询并发完成应明显小于串行 240ms
    assert elapsed < 0.20


def test_rate_limit_blocks_excess_requests(monkeypatch):
    """Scenario: 单用户触发速率限制 -> HTTP 429"""
    monkeypatch.setattr("app.config.settings.rate_limit_enabled", True)
    for _ in range(3):
        rate_limit.check_rate_limit("user-rl", limit=3)
    with pytest.raises(HTTPException) as exc:
        rate_limit.check_rate_limit("user-rl", limit=3)
    assert exc.value.status_code == 429


def test_llm_gateway_timeout_pool_and_fallback(monkeypatch):
    """Scenario: LLM 复用连接池、配置超时、支持主备模型降级链"""
    m1 = llm.get_chat_model()
    m2 = llm.get_chat_model()
    assert m1.http_async_client is m2.http_async_client
    assert m1.request_timeout == 30.0

    monkeypatch.setattr("app.config.settings.chat_fallback_model", "backup-model")
    chain = llm.get_chat_model_with_fallback()
    assert hasattr(chain, "fallbacks")
    assert len(chain.fallbacks) == 1
    assert chain.fallbacks[0].model_name == "backup-model"
