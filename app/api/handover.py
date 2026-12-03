"""v2.0 人工坐席接管与转人工 API (change-05)。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core import handover
from app.core.auth import AuthUser, require_roles
from app.db import repository

router = APIRouter()


class TransferHumanRequest(BaseModel):
    conversation_id: int
    reason: str = Field(default="", max_length=500)


class AgentReplyRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


@router.post("/api/actions/transfer-human")
async def transfer_human(
    req: TransferHumanRequest,
    user: AuthUser = Depends(require_roles("customer", "admin")),
) -> dict:
    """买家点击转人工：校验会话归属，切换为 QUEUING 并生成坐席交接包。"""
    conv = await repository.get_conversation(req.conversation_id)
    if conv is None or (not user.is_dev_fallback and user.role != "admin" and conv.user_id != user.user_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    rec = handover.request_handover(
        req.conversation_id,
        conv.user_id,
        summary=conv.summary or "",
        reason=req.reason,
    )
    return {"ok": True, "handover": rec.model_dump()}


@router.get("/api/handover/queue")
async def handover_queue(
    status: str | None = None,
    user: AuthUser = Depends(require_roles("csr", "admin")),
) -> dict:
    items = handover.list_queue(status)  # type: ignore[arg-type]
    return {"items": [r.model_dump() for r in items]}


@router.post("/api/handover/{conversation_id}/accept")
async def accept_handover(
    conversation_id: int,
    user: AuthUser = Depends(require_roles("csr", "admin")),
) -> dict:
    try:
        rec = handover.accept_handover(conversation_id, agent_id=user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"ok": True, "handover": rec.model_dump()}


@router.post("/api/handover/{conversation_id}/reply")
async def agent_reply(
    conversation_id: int,
    req: AgentReplyRequest,
    user: AuthUser = Depends(require_roles("csr", "admin")),
) -> dict:
    rec = handover.get_record(conversation_id)
    if rec is None or rec.status != "HUMAN_HOSTED":
        raise HTTPException(status_code=409, detail="该会话当前未被人工坐席接管")
    msg_id = await repository.append_message(
        conversation_id, "assistant", content=f"[人工客服 {user.user_id}] {req.content}",
    )
    return {"ok": True, "message_id": msg_id}


@router.post("/api/handover/{conversation_id}/release")
async def release_handover(
    conversation_id: int,
    user: AuthUser = Depends(require_roles("csr", "admin")),
) -> dict:
    agent_id = None if user.role == "admin" else user.user_id
    try:
        rec = handover.release_handover(conversation_id, agent_id=agent_id)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"ok": True, "handover": rec.model_dump()}
