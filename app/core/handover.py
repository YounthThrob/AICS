"""v2.0 AI/人工会话托管状态机 (change-05)。

状态流转:
  AI_HOSTED ──(转人工)──▶ QUEUING ──(坐席接入)──▶ HUMAN_HOSTED
      ▲                                                 │
      └───────────────(坐席结单/交回 AI)────────────────┘

处于 QUEUING 或 HUMAN_HOSTED 期间，AI 自动回复被严格静音，杜绝人工服务期间 AI 插嘴。
"""
import datetime as dt
import logging
from typing import Literal

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

HandoverStatus = Literal["AI_HOSTED", "QUEUING", "HUMAN_HOSTED", "CLOSED"]


class HandoverRecord(BaseModel):
    conversation_id: int
    user_id: str
    status: HandoverStatus = "AI_HOSTED"
    assigned_agent_id: str | None = None
    summary: str = ""
    reason: str = ""
    updated_at: str = Field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))


_records: dict[int, HandoverRecord] = {}


def get_record(conversation_id: int) -> HandoverRecord | None:
    return _records.get(conversation_id)


def get_status(conversation_id: int) -> HandoverStatus:
    rec = _records.get(conversation_id)
    return rec.status if rec else "AI_HOSTED"


def is_ai_muted(conversation_id: int) -> bool:
    """排队或人工接管期间静音 AI。"""
    return get_status(conversation_id) in ("QUEUING", "HUMAN_HOSTED")


def request_handover(
    conversation_id: int,
    user_id: str,
    *,
    summary: str = "",
    reason: str = "",
) -> HandoverRecord:
    """C 端发起转人工：AI_HOSTED → QUEUING。"""
    cur = _records.get(conversation_id)
    if cur and cur.status == "HUMAN_HOSTED":
        return cur
    rec = HandoverRecord(
        conversation_id=conversation_id,
        user_id=user_id,
        status="QUEUING",
        assigned_agent_id=None,
        summary=summary,
        reason=reason,
    )
    _records[conversation_id] = rec
    logger.info("handover queued conv=%s user=%s", conversation_id, user_id)
    return rec


def accept_handover(conversation_id: int, agent_id: str) -> HandoverRecord:
    """坐席接入：QUEUING → HUMAN_HOSTED。"""
    rec = _records.get(conversation_id)
    if rec is None or rec.status != "QUEUING":
        raise ValueError(f"会话 {conversation_id} 当前不在人工排队状态")
    rec.status = "HUMAN_HOSTED"
    rec.assigned_agent_id = agent_id
    rec.updated_at = dt.datetime.now().isoformat(timespec="seconds")
    logger.info("handover accepted conv=%s agent=%s", conversation_id, agent_id)
    return rec


def release_handover(conversation_id: int, agent_id: str | None = None) -> HandoverRecord:
    """坐席结束服务并交回 AI：HUMAN_HOSTED / QUEUING → AI_HOSTED。"""
    rec = _records.get(conversation_id)
    if rec is None or rec.status == "AI_HOSTED":
        raise ValueError(f"会话 {conversation_id} 当前未处于人工托管状态")
    if agent_id and rec.assigned_agent_id and rec.assigned_agent_id != agent_id:
        raise ValueError("仅当前接管坐席或管理员可释放该会话")
    rec.status = "AI_HOSTED"
    rec.assigned_agent_id = None
    rec.updated_at = dt.datetime.now().isoformat(timespec="seconds")
    logger.info("handover released conv=%s -> AI_HOSTED", conversation_id)
    return rec


def list_queue(status: HandoverStatus | None = None) -> list[HandoverRecord]:
    items = list(_records.values())
    if status:
        items = [r for r in items if r.status == status]
    return items


def reset() -> None:
    """仅供单测清理状态。"""
    _records.clear()
