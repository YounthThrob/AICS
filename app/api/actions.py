# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import SQLAlchemyError

from app.core import refund_rules
from app.core.auth import AuthUser, require_roles
from app.core.idempotency import make_key, store as idem_store
from app.db import repository
from app.graph import runtime
from app.tools import business
from app.schemas.actions import (
    CreateRefundRequest,
    CreateRefundResponse,
    CreateTicketRequest,
    CreateTicketResponse,
    ResumeRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter()


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def _verify_conv_owner(conversation_id: int, user: AuthUser) -> None:
    """校验会话归属(开发关闭鉴权回落态跳过,生产/鉴权态严格拦截)。"""
    if user.is_dev_fallback:
        return
    conv = await repository.get_conversation(conversation_id)
    if conv is None or conv.user_id != user.user_id:
        raise HTTPException(status_code=404, detail="会话不存在")


@router.post("/api/actions/create-ticket", response_model=CreateTicketResponse)
async def create_ticket_action(
    req: CreateTicketRequest,
    user: AuthUser = Depends(require_roles("customer", "admin")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CreateTicketResponse:
    """建工单按钮:用户点了才写 tickets 表(支持幂等键防重放)。"""
    await _verify_conv_owner(req.conversation_id, user)
    if idempotency_key:
        ikey = make_key(user.user_id, "create-ticket", idempotency_key)
        cached = await idem_store.get(ikey)
        if cached is not None:
            return CreateTicketResponse(**cached)
    try:
        ticket_no = await repository.create_ticket(
            req.conversation_id, req.description, req.ticket_type)
    except SQLAlchemyError:
        logger.exception("建工单失败 conv=%s", req.conversation_id)
        raise HTTPException(status_code=503, detail="工单系统暂时不可用,请稍后重试")
    resp = CreateTicketResponse(ticket_no=ticket_no)
    if idempotency_key:
        await idem_store.set(make_key(user.user_id, "create-ticket", idempotency_key), resp.model_dump())
    return resp


@router.post("/api/actions/create-refund", response_model=CreateRefundResponse)
async def create_refund_action(
    req: CreateRefundRequest,
    user: AuthUser = Depends(require_roles("customer", "admin")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CreateRefundResponse:
    """退款表单提交:校验会话与订单归属 + 确定性退款规则校验 + 幂等防重放后落库。"""
    await _verify_conv_owner(req.conversation_id, user)
    if not user.is_dev_fallback:
        if not business.owns_order(user.user_id, req.order_id):
            raise HTTPException(status_code=403, detail="无权对该订单发起退款")
        elig = refund_rules.check_refund_eligibility(user.user_id, req.order_id, skip_ownership=True)
        if not elig.eligible:
            raise HTTPException(status_code=400, detail=elig.reason_text)
    if idempotency_key:
        ikey = make_key(user.user_id, "create-refund", idempotency_key)
        cached = await idem_store.get(ikey)
        if cached is not None:
            return CreateRefundResponse(**cached)
    desc = f"退款申请 订单号={req.order_id} 原因={req.reason}"
    try:
        ticket_no = await repository.create_ticket(req.conversation_id, desc, "退款")
    except SQLAlchemyError:
        logger.exception("退款单创建失败 conv=%s", req.conversation_id)
        raise HTTPException(status_code=503, detail="退款系统暂时不可用,请稍后重试")
    resp = CreateRefundResponse(ticket_no=ticket_no)
    if idempotency_key:
        await idem_store.set(make_key(user.user_id, "create-refund", idempotency_key), resp.model_dump())
    return resp


@router.post("/api/actions/resume")
async def resume_action(
    req: ResumeRequest,
    user: AuthUser = Depends(require_roles("customer", "admin")),
):
    """中断续跑(SSE,事件与 /api/chat 同构):强制校验会话归属防 IDOR。"""
    if req.order_id is None and req.confirmed is None:
        raise HTTPException(status_code=400, detail="order_id 与 confirmed 至少传一个")
    resume_value = req.order_id if req.order_id is not None else {"confirmed": bool(req.confirmed)}

    async def event_stream() -> AsyncIterator[str]:
        try:
            stream_it = (
                runtime.stream_resume(req.conversation_id, resume_value)
                if user.is_dev_fallback
                else runtime.stream_resume(req.conversation_id, resume_value, user_id=user.user_id)
            )
            async for ev in stream_it:
                if ev["type"] == "tool":
                    yield _sse({"event": "tool", "name": ev["name"]})
                elif ev["type"] == "delta":
                    yield _sse({"delta": ev["text"]})
                elif ev["type"] == "citations":
                    yield _sse({"event": "citations", "items": ev["items"]})
                elif ev["type"] == "actions":
                    yield _sse({"event": "actions", "items": ev["items"]})
                elif ev["type"] == "interrupt":
                    yield _sse({"event": "interrupt",
                                **{k: v for k, v in ev.items() if k != "type"}})
                elif ev["type"] == "done":
                    yield _sse({"event": "done", "conversation_id": ev["conversation_id"]})
        except runtime.ConversationNotFound:
            yield "event: error\n"
            yield _sse({"message": "会话不存在"})
            return
        except Exception:
            logger.exception("续跑失败 conv=%s", req.conversation_id)
            yield "event: error\n"
            yield _sse({"message": "上游暂时不可用,请稍后重试"})
            return
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
