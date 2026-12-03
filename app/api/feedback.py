# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
"""ch09 飞轮入口3:用户反馈没解决。👎 落 low_confidence_questions(source=user_feedback),
快照尽力回捞(checkpointer 里最近一轮的 retrieved_snapshot,问题对得上才用);👍 只记日志。"""
import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import AuthUser, require_roles
from app.db import repository
from app.graph import runtime
from app.schemas.feedback import FeedbackRequest, FeedbackResponse

logger = logging.getLogger(__name__)
router = APIRouter()


def _same_question(a: str, b: str) -> bool:
    return "".join(a.split()) == "".join(b.split())


_KNOWLEDGE_POOL_REASONS = {None, "missing_knowledge", "bad_answer"}


@router.post("/api/feedback", response_model=FeedbackResponse)
async def submit_feedback(
    req: FeedbackRequest,
    user: AuthUser = Depends(require_roles("customer", "admin")),
) -> FeedbackResponse:
    if not user.is_dev_fallback and user.role != "admin":
        conv = await repository.get_conversation(req.conversation_id)
        if conv is None or conv.user_id != user.user_id:
            raise HTTPException(status_code=404, detail="会话不存在")
    if req.rating == "up":
        logger.info("feedback up conv=%s q=%r(只记日志,不落库)", req.conversation_id, req.question[:40])
        return FeedbackResponse(pooled=False)

    # v2.0 change-06: 非知识类归因(如对平台政策不满/工具异常)不污染知识缺口池
    if req.reason_type not in _KNOWLEDGE_POOL_REASONS:
        logger.info("feedback down 非知识归因(%s) conv=%s q=%r(记体验指标,不进知识缺口池)",
                    req.reason_type, req.conversation_id, req.question[:40])
        return FeedbackResponse(pooled=False)

    snapshot = None
    try:
        turn = await runtime.get_turn_snapshot(req.conversation_id)
        if turn["snapshot"] and _same_question(turn["question"], req.question):
            snapshot = turn["snapshot"]
    except Exception:
        logger.warning("feedback 快照回捞失败 conv=%s(照常落池)", req.conversation_id, exc_info=True)

    await repository.insert_low_confidence(
        req.conversation_id, req.question, "user_feedback", "用户反馈未解决",
        retrieved_chunks=snapshot,
    )
    logger.info("feedback down conv=%s 已落池 快照=%s", req.conversation_id,
                "有" if snapshot else "无")
    return FeedbackResponse(pooled=True)
