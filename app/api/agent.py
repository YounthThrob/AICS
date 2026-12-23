# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
import logging

from fastapi import APIRouter, Depends, HTTPException
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy.exc import SQLAlchemyError

from app.core.auth import AuthUser, require_roles, resolve_user_id
from app.core.rate_limit import check_rate_limit
from app.graph import runtime
from app.graph.nodes import resolve_answer
from app.schemas.agent import AgentRequest, AgentResponse, ToolCallView, ToolResultView

logger = logging.getLogger(__name__)
router = APIRouter()


def _extract_views(messages):
    """从给定消息片段提取工具调用/结果视图。"""
    calls, results = [], []
    for m in messages:
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                calls.append(ToolCallView(id=tc["id"], name=tc["name"], args=tc["args"]))
        elif isinstance(m, ToolMessage):
            results.append(ToolResultView(
                tool_call_id=m.tool_call_id, name=m.name or "", ok=(m.status != "error"),
                content=m.content))
    return calls, results


def _views_from_state(state):
    """从终态 messages 重建工具调用/结果轨迹(供评估/单测看模型选了什么工具)。"""
    return _extract_views(state.get("messages", []))


def _turn_views_from_state(state):
    """仅提取最后一条 HumanMessage 之后的本轮工具调用/结果,避免多轮历史串扰。"""
    msgs = state.get("messages", [])
    last_human_idx = -1
    for idx, m in enumerate(msgs):
        if isinstance(m, HumanMessage):
            last_human_idx = idx
    turn_msgs = msgs[last_human_idx + 1:] if last_human_idx >= 0 else msgs
    return _extract_views(turn_msgs)


@router.post("/api/agent", response_model=AgentResponse)
async def run_agent(
    req: AgentRequest,
    user: AuthUser = Depends(require_roles("customer", "admin")),
) -> AgentResponse:
    effective_user_id = resolve_user_id(user, req.user_id)
    check_rate_limit(effective_user_id)
    try:
        out = await runtime.run_turn(effective_user_id, req.message, req.conversation_id)
    except runtime.ConversationBusyError:
        raise HTTPException(status_code=409, detail="上一条消息正在处理中，请稍候再试")
    except runtime.ConversationNotFound:
        raise HTTPException(status_code=404, detail="会话不存在")
    except SQLAlchemyError:
        logger.exception("数据库错误 user_id=%s", req.user_id)
        raise HTTPException(status_code=503, detail="数据库暂时不可用,请稍后重试")
    except Exception:
        logger.exception("图编排失败 user_id=%s", req.user_id)
        raise HTTPException(status_code=502, detail="上游模型暂时不可用,请稍后重试")

    state = out["state"]
    calls, results = _views_from_state(state)
    turn_calls, turn_results = _turn_views_from_state(state)
    return AgentResponse(
        conversation_id=out["conversation_id"],
        answer=resolve_answer(state),
        tool_calls=calls,
        tool_results=results,
        turn_tool_calls=turn_calls,
        turn_tool_results=turn_results,
        suggested_actions=runtime.dedup_actions(state.get("suggested_actions", [])),
        interrupt=out.get("interrupt"),
        intent=str(state.get("intent") or ""),
        intents=list(state.get("intents") or []),
        route=str(state.get("route") or ""),
        tokens_used=int(state.get("tokens_used") or 0),
        trace=dict(state.get("trace") or {}),
    )
