# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
"""ch07 验收配套:会话列表 + 历史消息回载(只读,前端多会话切换用)。"""
from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import AuthUser, require_roles, resolve_user_id
from app.db import repository

router = APIRouter()


@router.get("/api/conversations")
async def list_conversations(
    user_id: str | None = None,
    user: AuthUser = Depends(require_roles("customer", "admin")),
):
    effective_user_id = user_id if (user.role == "admin" and user_id) else resolve_user_id(user, user_id)
    items = await repository.list_conversations(effective_user_id)
    return {"items": items}


@router.get("/api/conversations/{conversation_id}/messages")
async def list_messages(
    conversation_id: int,
    user: AuthUser = Depends(require_roles("customer", "admin")),
):
    conv = await repository.get_conversation(conversation_id)
    if conv is None or (not user.is_dev_fallback and user.role != "admin" and conv.user_id != user.user_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    msgs = await repository.list_dialog_messages(conversation_id)
    return {"items": [
        {"role": m.role, "content": m.content or "",
         "created_at": m.created_at.isoformat() if m.created_at else None}
        for m in msgs
    ]}
