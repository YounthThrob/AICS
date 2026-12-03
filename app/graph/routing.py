# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
from langchain_core.messages import AIMessage

from app.config import settings

# 意图 → 路由出口映射(兼容 v1.0 九类 + v2.0 细化售后/退货进度/保修维修)
INTENT_TO_ROUTE: dict[str, str] = {
    "投诉": "escalate",
    "闲聊": "fallback_script",
    "其他": "fallback_script",
    "商品咨询": "knowledge",
    "退款退货": "refund_flow",
    "退款申请": "refund_flow",
    "售后": "refund_flow",       # 保留 v1.0 兼容键;v2.0 analyze_turn 已细分为保修维修/退货进度/退款申请
    "保修维修": "business",      # v2.0 change-03: 走 query_warranty 等售后工具,不再误进退款链
    "退货进度": "business",      # v2.0 change-03: 走 query_return_status,不再误进退款链
    "人工": "business",
    "物流": "business",
    "订单": "business",
}

_BUSINESS_INTENTS = {"物流", "订单", "人工", "保修维修", "退货进度"}


def route_by_intent(state) -> str:
    """按单意图或多标签意图分流(v2.0 change-03):
    - 仅纯闲聊/纯其他 → fallback_script
    - 仅纯投诉(不含具体业务诉求) → escalate
    - 复合意图(含业务+知识 / 投诉+业务 / 退款+其他) → hybrid_prefetch
    - 其余单一意图按 INTENT_TO_ROUTE 分流。"""
    intents = state.get("intents") or []
    if len(intents) >= 2:
        non_complaint = [i for i in intents if i != "投诉"]
        # 投诉 + 单一/多项业务诉求 → 走混合预取(先安抚再办事),绝不直接被纯投诉模板截断
        if non_complaint:
            if len(non_complaint) == 1 and non_complaint[0] == "商品咨询":
                return "knowledge"
            if len(non_complaint) == 1 and non_complaint[0] in _BUSINESS_INTENTS:
                return "business"
            return "hybrid_prefetch"
        return "escalate"
    primary = intents[0] if intents else state.get("intent", "")
    return INTENT_TO_ROUTE.get(primary, "business")


def confidence_gate(state) -> str:
    """知识路生成前证据闸:强放行、弱兜底。"""
    return "strong" if state.get("evidence_strong") else "weak"


def should_continue(state) -> str:
    """ReAct 停止条件:无 tool_calls 就收敛,步数封顶走安全收口节点,否则继续。"""
    last = state["messages"][-1]
    has_tool_calls = isinstance(last, AIMessage) and bool(last.tool_calls)
    if not has_tool_calls:
        return "stop"
    if state.get("steps", 0) >= settings.max_agent_steps:
        return "limit_reached"
    return "continue"
