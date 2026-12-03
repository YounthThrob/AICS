"""v2.0 change-06 反馈归因分流、两阶段查重、高频驳回重开、有效期过滤与 Outbox 同步测试。

严格对照 openspec/changes/change-06-knowledge-flywheel-and-cdc/specs/flywheel-and-kb-sync/spec.md。
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.feedback import router as feedback_router
from app.core import flywheel, retrieval
from app.kb.outbox import KbSyncOutbox


def test_feedback_policy_dissatisfied_does_not_pollute_knowledge_pool(monkeypatch):
    """Scenario: 用户因对平台政策不满点踩不进入知识缺口池;知识缺失则正常落池"""
    insert_mock = AsyncMock(return_value=1)
    monkeypatch.setattr("app.db.repository.insert_low_confidence", insert_mock)
    monkeypatch.setattr("app.graph.runtime.get_turn_snapshot", AsyncMock(return_value={"question": "", "snapshot": []}))

    app = FastAPI()
    app.include_router(feedback_router)
    client = TestClient(app)

    # 1. policy_dissatisfied → 不进知识池
    r1 = client.post("/api/feedback", json={
        "conversation_id": 1, "rating": "down", "question": "为什么不给退", "reason_type": "policy_dissatisfied",
    })
    assert r1.status_code == 200
    assert r1.json()["pooled"] is False
    assert insert_mock.await_count == 0

    # 2. missing_knowledge → 正常落知识缺口池
    r2 = client.post("/api/feedback", json={
        "conversation_id": 1, "rating": "down", "question": "猫砂盆支持 110V 电压吗", "reason_type": "missing_knowledge",
    })
    assert r2.status_code == 200
    assert r2.json()["pooled"] is True
    assert insert_mock.await_count == 1


def test_two_stage_dedup_finds_match_beyond_200_candidates():
    """Scenario: 历史待审项超过 200 条（如 500 条）仍能精准召回第 450 条"""
    candidates = [
        {"id": i, "normalized_question": f"商品编号 {i} 的保修条款说明", "review_status": "待审", "occurrence_count": 1}
        for i in range(1, 501)
    ]
    candidates[449]["normalized_question"] = "新疆包邮门槛是多少"

    top = flywheel.select_dedup_candidates("新疆买多少包邮免邮费", candidates, top_k=10)
    assert len(top) == 10
    assert any(c["id"] == 450 for c in top)


@pytest.mark.asyncio
async def test_flywheel_reopens_high_frequency_rejected_item(monkeypatch):
    """高频爆发的已驳回缺口达到阈值时自动重开为「待审」"""
    monkeypatch.setattr("app.config.settings.flywheel_reopen_threshold", 10)
    monkeypatch.setattr(
        flywheel.repository, "fetch_unmatched_low_conf",
        AsyncMock(return_value=[SimpleNamespace(id=1, raw_question="大促满减能叠加优惠券吗")]),
    )
    monkeypatch.setattr(
        flywheel.repository, "list_review_candidates",
        AsyncMock(return_value=[{
            "id": 77, "normalized_question": "大促满减能否叠加优惠券",
            "review_status": "驳回", "occurrence_count": 9,
        }]),
    )
    monkeypatch.setattr(
        flywheel, "normalize_and_match",
        AsyncMock(return_value=flywheel.NormalizeResult(
            normalized_question="大促满减能否叠加优惠券", matched_question_id=77, ai_suggested_answer="",
        )),
    )
    monkeypatch.setattr(flywheel.repository, "increment_occurrence", AsyncMock())
    reopen_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(flywheel.repository, "reopen_review_item", reopen_mock)
    monkeypatch.setattr(flywheel.repository, "set_matched_review", AsyncMock())

    stats = await flywheel.process_pending()
    assert stats["merged"] == 1
    assert stats["reopened"] == 1
    reopen_mock.assert_awaited_once_with(77)


def test_filter_active_chunks_excludes_expired_and_inactive():
    """Scenario: 过期的双十一活动规则与已下架条目不再被召回"""
    now = 1_800_000_000
    hits = [
        {"id": 1, "question": "现行价保规则", "is_active": True, "effective_to": 0},
        {"id": 2, "question": "双十一价保规则", "is_active": True, "effective_to": now - 3600},
        {"id": 3, "question": "已下架旧规则", "is_active": False, "effective_to": 0},
        {"id": 4, "question": "未生效预告规则", "is_active": True, "effective_from": now + 3600},
    ]
    active = retrieval.filter_active_chunks(hits, now_ts=now)
    assert [h["id"] for h in active] == [1]


@pytest.mark.asyncio
async def test_kb_outbox_drains_upsert_and_delete_events():
    """Scenario: 下架知识条目通过 Outbox 同步删除 Milvus 向量"""
    ob = KbSyncOutbox(max_retries=2)
    ob.enqueue(88, "delete")
    ob.enqueue(89, "upsert")

    deleted, upserted = [], []

    async def on_upsert(cid: int):
        upserted.append(cid)

    async def on_delete(cid: int):
        deleted.append(cid)

    stats = await ob.drain(on_upsert=on_upsert, on_delete=on_delete)
    assert stats == {"done": 2, "retried": 0, "failed": 0}
    assert deleted == [88]
    assert upserted == [89]
    assert ob.pending_events() == []
