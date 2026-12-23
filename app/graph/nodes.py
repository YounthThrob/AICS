# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
import asyncio
import json
import logging
import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.types import interrupt

from app.config import settings
from app.core import coref
from app.core import intent as intent_mod
from app.core import memory
from app.core import query_understanding, refund_rules, retrieval, selfcheck
from app.core.confidence import compute_evidence_confidence, snapshot_from_hits
from app.core.llm import get_chat_model
from app.core.observability import tag_intent
from app.core.prompts import (
    AGENT_SYSTEM, COMPLAINT_REPLY_TEXT, EMPATHY_HINT, FALLBACK_REPLY_TEXT,
    REFUND_JUDGE_HINT, SCRIPT_REPLY_CHITCHAT, SCRIPT_REPLY_OTHER,
)
from app.db import repository
from app.graph.routing import INTENT_TO_ROUTE, route_by_intent
from app.tools import business, engine, registry

logger = logging.getLogger(__name__)

COMPLAINT_REPLY = COMPLAINT_REPLY_TEXT
FALLBACK_REPLY = FALLBACK_REPLY_TEXT


def _user_text(state) -> str:
    for m in reversed(state.get("messages", [])):
        if isinstance(m, HumanMessage):
            return m.content or ""
    return ""


def _history_text(state, max_turns: int = 6) -> str:
    """摘要行 + 滑窗内最近若干轮(不含本轮最后一条 human),供 coref/意图读上下文。
    ch07:先按摘要边界切窗再取尾——跨滑窗的指代(「最开始那个订单」)靠摘要行兜住。"""
    msgs = memory.build_window(state.get("messages", []),
                               state.get("summary_upto_msg_id") or 0,
                               state.get("layer1_from_msg_id") or 0)
    prior = msgs[:-1] if msgs else []
    lines = []
    for m in prior[-max_turns:]:
        role = "用户" if isinstance(m, HumanMessage) else "客服"
        text = m.content if isinstance(m.content, str) else ""
        if text:
            lines.append(f"{role}:{text}")
    body = "\n".join(lines)
    head = memory.summary_line(state.get("summary"))
    return f"{head}\n{body}".strip() if head else body


# 4+ 位连续数字或 MH 前缀单号;结合用户订单集合精准匹配,并排除年份(如 2026款/2026年)误抓
_ORDER_RE = re.compile(r"(?:MH\d{4,}|(?<!\d)\d{4,}(?!\d))")
_YEAR_SUFFIX_RE = re.compile(r"(?<!\d)(20[2-3]\d)\s*[年款]")


def _extract_order_id(text: str, user_orders: list[dict] | None = None) -> str | None:
    if not text:
        return None
    candidates = _ORDER_RE.findall(text)
    if not candidates:
        return None
    if user_orders:
        owned = {str(o.get("order_id", "")) for o in user_orders}
        for c in candidates:
            if c in owned:
                return c
    years = set(_YEAR_SUFFIX_RE.findall(text))
    for c in candidates:
        if c not in years:
            return c
    return candidates[0]


async def fetch_order(state) -> dict:
    """退款子流程第一步:抽订单号;缺了、或者报的不是自己的单,都 interrupt 弹订单选择器
    等前端点选(resume 回填);拿到后 order_snapshot 取订单数据并执行确定性退款资格校验。
    interrupt 之前只做只读(resume 时本节点从头重跑)。"""
    uid = state.get("user_id", "")
    orders = business.list_user_orders(uid)
    oid = state.get("order_id") or _extract_order_id(
        state.get("resolved_query") or _user_text(state), user_orders=orders)
    while not business.owns_order(uid, str(oid or "")):
        oid = interrupt({"type": "select_order", "orders": orders})    # resume 回填订单号
    data = business.order_snapshot(oid)
    elig = refund_rules.check_refund_eligibility(uid, oid, order_data=data, skip_ownership=True)
    return {"order_id": oid, "order_data": data, "refund_eligibility": elig.model_dump(),
            "trace": {"fetch_order": {"order_id": oid, "eligible": elig.eligible,
                                      "reason_code": elig.reason_code}}}


async def retrieve_policy(state) -> dict:
    """退款子流程强制检索政策:Query 扩写 3 条 → 多 query 各检索一次 → 按 chunk id 去重合并
    (保留每 id 最高分)→ 按分降序拼编号证据。产出注入 main_agent 作「能不能退」的判据(README L194:
    不让模型凭记忆答)。库里知识一份,扩写只在检索侧现查现用。"""
    base = state.get("resolved_query") or _user_text(state)
    od = state.get("order_data") or {}
    seed = f"{base} {od.get('status', '')}".strip()
    queries = await query_understanding.expand_queries(seed)

    merged: dict = {}                       # chunk id -> 最高分 hit
    results = await asyncio.gather(
        *(retrieval.search_knowledge(q, strategy="hybrid_rerank", bm25_text=q) for q in queries),
        return_exceptions=True,
    )
    for q, res in zip(queries, results):
        if isinstance(res, Exception):
            logger.warning("政策扩写检索失败(已跳过) q=%r err=%s", q, type(res).__name__)
            continue
        for h in res:
            cur = merged.get(h["id"])
            if cur is None or h["rerank_score"] > cur["rerank_score"]:
                merged[h["id"]] = h
    ranked = sorted(merged.values(), key=lambda h: h["rerank_score"], reverse=True)
    arranged = retrieval.arrange_head_tail(ranked)
    citations = [
        {"n": i + 1, "id": h["id"], "section_path": h["section_path"],
         "question": h["question"], "answer": h["answer"], "content_type": h["content_type"]}
        for i, h in enumerate(arranged)
    ]
    evidence = "\n".join(f"[{c['n']}] {c['question']}: {c['answer']}" for c in citations)
    return {"evidence": evidence, "citations": citations,
            "trace": {"retrieve_policy": {"queries": queries, "hits": len(ranked)}}}


async def script_reply(state) -> dict:
    """fallback_script 出口:闲聊/其他 兜底话术(零模型),按 intent 分文案——闲聊把话题引回产品,
    其他请用户说具体些。分流后立即命中、不进 Agent。
    (与 ch05 知识路证据弱的 fallback_reply 是两码事,名字相近但不同节点、不同触发点,勿混。)"""
    text = SCRIPT_REPLY_OTHER if state.get("intent") == "其他" else SCRIPT_REPLY_CHITCHAT
    return {"answer": text, "trace": {"route": "fallback_script"}}


async def complaint_reply(state) -> dict:
    """投诉:安抚话术 + 转人工/建工单两个可选项(后端不执行,交前端自选)。"""
    actions = [
        {"type": "transfer_human"},
        {"type": "create_ticket",
         "draft": {"description": _user_text(state), "ticket_type": "投诉"}},
    ]
    return {"answer": COMPLAINT_REPLY, "suggested_actions": actions,
            "trace": {"route": "complaint"}}


async def fallback_reply(state) -> dict:
    """置信度兜底:证据弱回兜底话术,并把问题落低置信池留给数据飞轮
    (ch09:source 打对标签 retrieval_low_conf/self_check,随条存召回快照给审核页)。
    话术让用户「联系人工客服」,转人工按钮就得一并递给前端(actions 帧),不能光嘴上说。"""
    source = state.get("fallback_source") or "retrieval_low_conf"
    signals = state.get("trace", {}).get("confidence_signals") or {}
    reason = (f"evidence_confidence={state.get('evidence_confidence', 0.0):.3f} "
              f"signals={json.dumps(signals, ensure_ascii=False)}")
    if source == "self_check":
        reason += f" self_check={state.get('trace', {}).get('self_check', '')}"
    # 快照语义三态:走了检索且有召回=列表;走了检索但零命中=[](审核页显示「已检索,零命中」,
    # 这是"真缺知识"的强信号);没走检索(非知识路兜底,fallback_source 为空)=NULL。
    walked_retrieval = bool(state.get("fallback_source"))
    snapshot = state.get("retrieved_snapshot") or ([] if walked_retrieval else None)
    await repository.insert_low_confidence(
        state.get("conversation_id"), _user_text(state), source, reason,
        retrieved_chunks=snapshot,
    )
    return {"answer": FALLBACK_REPLY,
            "suggested_actions": [{"type": "transfer_human"}],
            "trace": {"route": "fallback"}}


async def resolve_reference(state) -> dict:
    """指代消解 + Query 改写(合一):吃最近几轮历史把半截话补成完整问句;已完整则透传。
    写 resolved_query,供 classify_intent 与 refund_flow 检索共用(意图识别不再改写)。"""
    query = _user_text(state)
    history = _history_text(state)
    # ch07 验收可观测:每轮必经此节点,摘要行+滑窗在这一条日志里直接可见
    # (model_ctx 只在进 main_agent 的路由才有,闲聊/兜底路由靠这条看)
    logger.info("history_ctx conv=%s(摘要行+滑窗,coref/意图共用)\n%s",
                state.get("conversation_id"), history or "(无历史)")
    resolved = await coref.resolve(query, history)
    mode = "rewrite" if resolved != query else "passthrough"
    return {"resolved_query": resolved, "trace": {"coref": mode}}


async def classify_intent(state) -> dict:
    """意图四件套:八类 + confidence + 「其他」兜底。吃 resolved_query(空则回落原话)+ 最近历史
    判当前意图(应对物流→退款→物流漂移)。把归属出口 route 落进 State(供 _agent_messages 判注入、
    log 留痕;route_by_intent 条件边按同一 INTENT_TO_ROUTE 分流,单一来源不漂移)。"""
    query = state.get("resolved_query") or _user_text(state)
    r = await intent_mod.classify(query, _history_text(state))
    intent, conf = r["intent"], r["confidence"]
    route = INTENT_TO_ROUTE.get(intent, "business")
    tag_intent(intent, conf)   # ch09:意图进当前 trace 的 metadata+tag,Cost Control 按意图分堆
    return {"intent": intent, "intent_confidence": conf, "route": route,
            "trace": {"intent": intent, "intent_confidence": conf, "route": route}}


async def analyze_turn(state) -> dict:
    """v2.0 change-03 合并前置节点:单次调用完成指代消解 + 多标签意图 + 情绪标记 + 检索扩展词。"""
    query = _user_text(state)
    history = _history_text(state)
    logger.info("history_ctx conv=%s(摘要行+滑窗)\n%s",
                state.get("conversation_id"), history or "(无历史)")
    r = await intent_mod.analyze_turn(query, history)
    resolved = r["resolved_query"]
    intents = r["intents"]
    primary = r["intent"]
    conf = r["confidence"]
    high_emotion = bool(r.get("high_emotion"))
    expanded = r.get("expanded_keywords") or []
    route = route_by_intent({"intents": intents, "intent": primary})
    tag_intent(primary, conf)
    mode = "rewrite" if resolved != query else "passthrough"
    return {
        "resolved_query": resolved,
        "intents": intents,
        "intent": primary,
        "intent_confidence": conf,
        "high_emotion": high_emotion,
        "expanded_keywords": expanded,
        "route": route,
        "trace": {
            "coref": mode,
            "intent": primary,
            "intents": intents,
            "intent_confidence": conf,
            "high_emotion": high_emotion,
            "route": route,
            "fastpath": bool(r.get("fastpath")),
        },
    }


async def prefetch_context(state) -> dict:
    """v2.0 change-03 复合意图预取节点:并行准备知识证据(若有商品咨询),弱证据不阻断主业务查单。"""
    intents = state.get("intents") or []
    out: dict = {"trace": {"hybrid_prefetch": intents}}
    if "商品咨询" in intents:
        kr = await retrieve_knowledge(state)
        out["evidence_confidence"] = kr.get("evidence_confidence", 0.0)
        out["retrieved_snapshot"] = kr.get("retrieved_snapshot", [])
        if kr.get("evidence_strong"):
            out["evidence_strong"] = True
            out["evidence"] = kr.get("evidence", "")
            out["citations"] = kr.get("citations", [])
        else:
            out["evidence_strong"] = False
            out["knowledge_weak_note"] = (
                "\n\n## 政策检索提示\n"
                "用户问题中的政策/规则部分未检索到充分依据，请如实说明该部分需人工确认，但仍正常处理其余订单/物流诉求。\n"
            )
            try:
                await repository.insert_low_confidence(
                    state.get("conversation_id"),
                    _user_text(state),
                    kr.get("fallback_source") or "retrieval_low_conf",
                    f"hybrid_prefetch evidence_confidence={kr.get('evidence_confidence', 0.0):.3f}",
                    retrieved_chunks=kr.get("retrieved_snapshot") or [],
                )
            except Exception:
                logger.warning("hybrid_prefetch 低置信落池失败(已忽略)", exc_info=True)
    return out


async def retrieve_knowledge(state) -> dict:
    """知识类强制检索(v2.0 change-03: 优先使用 resolved_query 修复多轮指代丢失;
    已有前置扩展词时复用,避免二次调 query_understanding)。"""
    query_raw = state.get("resolved_query") or _user_text(state)
    pre_expanded = state.get("expanded_keywords") or []
    if pre_expanded:
        query = query_raw
        expanded = pre_expanded
    else:
        u = await query_understanding.understand(query_raw)
        query = u["standard"]
        expanded = u["expanded"]
    bm25_text = query + (" " + " ".join(expanded) if expanded else "")
    # 超短句（如「包邮吗」）补入前 2 个扩展词参与向量与精排，避免信息量不足导致低分误拒答
    search_query = f"{query} {' '.join(expanded[:2])}".strip() if (len(query.strip()) <= 6 and expanded) else query

    hits = await retrieval.search_knowledge(
        search_query, strategy="hybrid_rerank", bm25_text=bm25_text)
    conf = compute_evidence_confidence(hits)

    # 低分扩展词二次回捞:仅首轮置信度未过闸且有扩展词时触发,高分主路径零额外延迟
    if conf.score < settings.evidence_confidence_threshold and expanded:
        kw_query = " ".join(expanded[:3]).strip()
        if kw_query and kw_query != search_query:
            hits2 = await retrieval.search_knowledge(
                kw_query, strategy="hybrid_rerank", bm25_text=bm25_text)
            conf2 = compute_evidence_confidence(hits2)
            if conf2.score > conf.score:
                hits, conf = hits2, conf2

    base = {"evidence_confidence": conf.score,
            "retrieved_snapshot": snapshot_from_hits(hits)}

    # 置信度闸(原机械闸升级):四信号加权总分低于校准阈值 → 证据弱,拒答落池
    if conf.score < settings.evidence_confidence_threshold:
        return {**base, "evidence_strong": False, "fallback_source": "retrieval_low_conf",
                "trace": {"forced_rag": True, "evidence_confidence": conf.score,
                          "confidence_signals": conf.signals}}

    # 语义闸:生成前自评证据够不够(README 的 useful 判断;ch09 修正:这才是 self_check 入口)
    ev_texts = [f"{h['question']} {h['answer']}" for h in hits]
    chk = await selfcheck.check_sufficient(query, ev_texts)
    if not chk["useful"]:
        return {**base, "evidence_strong": False, "fallback_source": "self_check",
                "trace": {"forced_rag": True, "evidence_confidence": conf.score,
                          "confidence_signals": conf.signals, "self_check": chk["reason"]}}

    arranged = retrieval.arrange_head_tail(hits)
    citations = [
        {"n": i + 1, "id": h["id"], "section_path": h["section_path"],
         "question": h["question"], "answer": h["answer"], "content_type": h["content_type"]}
        for i, h in enumerate(arranged)
    ]
    evidence = "\n".join(f"[{c['n']}] {c['question']}: {c['answer']}" for c in citations)
    return {**base, "evidence_strong": True, "evidence": evidence, "citations": citations,
            "trace": {"forced_rag": True, "evidence_confidence": conf.score,
                      "confidence_signals": conf.signals}}


async def confidence_check(state) -> dict:
    """置信度兜底(生成前证据闸)的实体节点:留痕门控决策供可观测;
    强/弱的实际分流在其后的条件边 confidence_gate(读 evidence_strong)。"""
    decision = "strong" if state.get("evidence_strong") else "weak"
    return {"trace": {"confidence": decision}}


_KNOWLEDGE_EVIDENCE_HINT = (
    "\n\n## 已检索到的知识证据(请据此作答,每个关键结论后标注来源编号如[1];"
    "证据已给,不要再调用 query_faq;仍可按需调用订单/物流等工具)\n"
    "型号编号逐字复制证据里的写法,证据里没有的型号不要写;带条件的结论要连条件一起说。\n"
)


def _turn_context(state) -> str:
    """本轮才有的材料:检索证据 + 退款路的订单数据。没有就返回空串。

    顺序不能反:REFUND_JUDGE_HINT 的措辞是「下面给出该订单数据与检索到的退换货政策证据」,
    它假设证据已在前文给过。"""
    parts = []
    ss = memory.summary_system(state.get("summary"))
    if ss is not None:
        parts.append("\n\n" + ss.content)     # 摘要排最前:它讲的是更早发生的事
    if state.get("high_emotion"):
        parts.append(EMPATHY_HINT)
    if state.get("evidence"):
        parts.append(_KNOWLEDGE_EVIDENCE_HINT + state["evidence"])
    if state.get("knowledge_weak_note"):
        parts.append(state["knowledge_weak_note"])
    if state.get("route") == "refund_flow":
        payload = {
            "order_data": state.get("order_data", {}),
            "refund_eligibility": state.get("refund_eligibility", {}),
        }
        parts.append(REFUND_JUDGE_HINT + json.dumps(payload, ensure_ascii=False))
    return "".join(parts)     # 三段文本逐字沿用原来的常量,一个字都不改:这次只挪位置,
                              # 措辞一起动的话出了问题分不清是缓存改动还是提示词改动


TURN_CTX_ID = "turn-ctx"   # 哨兵:日志里据此把注入块跟真实用户消息分开。只能用 id 不能用 name
                           # ——name 会被序列化发给上游,改变请求字节;id 不会。


def _with_turn_context(window: list, turn_ctx: str) -> list:
    """把本轮材料插在滑窗里最后一条用户消息之后。

    插在这个位置而不是整个列表末尾,是为了 ReAct 轮内也能命中前缀缓存:第 2 步的
    [Sys, 用户问, 材料, AI, Tool] 完整包含第 1 步的 [Sys, 用户问, 材料] 作前缀;
    追加到末尾则第 2 步变成 [Sys, 用户问, AI, Tool, 材料],公共前缀只到用户问那条。
    窗口里没有用户消息(极端裁剪回退分支)时退化成追加到末尾,不抛异常。"""
    msg = HumanMessage(turn_ctx, id=TURN_CTX_ID)
    for i in range(len(window) - 1, -1, -1):
        if isinstance(window[i], HumanMessage):
            return [*window[:i + 1], msg, *window[i + 1:]]
    return [*window, msg]


def _agent_messages(state) -> list:
    """拼装顺序固定(ch07):人设+红线 system → 滑窗原文 → 摘要与本轮材料(紧跟用户那句)。

    整条消息列表里**只有一条 SystemMessage**,内容恒为 AGENT_SYSTEM。这不是洁癖:
    上游的 chat template 会把列表里所有 system 消息上提、合并成一个头部块渲染,所以
    「摘要单独放第二条 system」等于把它拼在了 AGENT_SYSTEM 后面,工具 schema 被挤到
    可变内容之后 —— 而 prompt caching 按渲染后的前缀精确匹配,于是整段前缀全 miss。
    实测:无摘要的会话 cache_read=2048,摘要一进 system 就掉到 0。
    摘要因此跟证据一起走用户侧那条消息。

    滑窗=两个锚点切三段(层 1 原文 / 层 2 半压 / 层 3 已进摘要不出现) + trim_messages
    token 兜底;State 全量历史不动,这里只现拼精简版。"""
    window = memory.build_window(state.get("messages", []),
                                 state.get("summary_upto_msg_id") or 0,
                                 state.get("layer1_from_msg_id") or 0)
    turn_ctx = _turn_context(state)
    if turn_ctx:
        window = _with_turn_context(window, turn_ctx)
    return [SystemMessage(AGENT_SYSTEM), *window]


def _log_model_context(state, msgs) -> None:
    """ch07 验收可观测:把实际发给模型的摘要与滑窗打进日志(log/app.log)。
    摘要本就几十到两百字,打全文;滑窗每条打角色+前 40 字。"""
    # 本轮材料块虽然也是 HumanMessage,但它不是用户说的话,从滑窗里摘出来单独报,
    # 否则「window=N条」会凭空多一条,验收时读不准
    ctx_block = next((m for m in msgs if getattr(m, "id", None) == TURN_CTX_ID), None)
    window = [m for m in msgs
              if not isinstance(m, SystemMessage) and getattr(m, "id", None) != TURN_CTX_ID]
    lines = []
    for m in window:
        text = m.content if isinstance(m.content, str) else ""
        lines.append(f"  [{m.type}] {text[:40]!r}")
    logger.info(
        "model_ctx conv=%s step=%s summary=%r window=%s条 本轮材料=%s tokens≈%s\n%s",
        state.get("conversation_id"), state.get("steps", 0),
        state.get("summary") or "(无)", len(window),
        f"{len(ctx_block.content)}字" if ctx_block else "无",
        memory.count_tokens(msgs), "\n".join(lines),
    )


async def main_agent(state, config=None) -> dict:
    """ReAct 推理步:调模型(带工具),累加 steps 与 token 消耗。
    注:streaming=True 下 ChatOpenAI 默认不回传 usage_metadata;usage 回传已在
    get_chat_model 统一收口(ch09 stream_usage=True),这里不再单独 bind。"""
    specs = await registry.get_all_specs()   # ch08 现问现拿:内置+MCP 合并清单,每轮现拉
    model = get_chat_model(streaming=True).bind_tools([s.tool for s in specs])
    msgs = _agent_messages(state)
    _log_model_context(state, msgs)   # ch07:摘要+滑窗进日志,验收 tail -f 可见
    ai: AIMessage = await model.ainvoke(msgs, config)
    usage = ai.usage_metadata or {}
    used = usage.get("total_tokens", 0)
    # 前缀缓存命中数:system + tools 那段稳定前缀有没有真被复用,只能靠上游报的这个数看。
    # 上游不报就是 0,不代表没命中(得去服务商控制台看),别据此下结论。
    cached = (usage.get("input_token_details") or {}).get("cache_read", 0)
    logger.info("agent_step conv=%s step=%s input=%s cache_read=%s total=%s",
                state.get("conversation_id"), state.get("steps", 0) + 1,
                usage.get("input_tokens", 0), cached, used)
    return {"messages": [ai],
            "steps": state.get("steps", 0) + 1,
            "tokens_used": state.get("tokens_used", 0) + used}


async def agent_tools(state) -> dict:
    """ReAct 行动步(ch08):一切工具经统一执行引擎。create_ticket(唯一写操作)走确认流——
    参数齐则节点顶部 interrupt 推工单预览(interrupt 前只做纯计算,resume 重跑安全,照 fetch_order
    范式);参数缺则交引擎按「校验拦下」回灌,模型自然向用户追问,不弹卡。
    submit_refund 仍拦成前端退款表单(ch06 语义不变)。"""
    last = state["messages"][-1]
    cid = state.get("conversation_id", 0)
    uid = state.get("user_id", "")
    specs = {s.name: s for s in await registry.get_all_specs()}   # ch08:执行侧同样现拉

    # 建工单确认:先纯校验(无副作用),参数齐才 interrupt;resume 回 {"confirmed": bool}
    ticket_calls = [tc for tc in last.tool_calls if tc["name"] == "create_ticket"]
    tspec = specs.get("create_ticket")
    decision = None
    if ticket_calls and tspec is not None \
            and engine.validate_args(tspec, dict(ticket_calls[0].get("args") or {})) is None:
        first_args = ticket_calls[0]["args"]
        decision = interrupt({"type": "confirm_ticket",
                              "preview": {"ticket_type": first_args.get("ticket_type", "咨询"),
                                          "description": first_args.get("description", "")}})

    tool_msgs = []
    actions = list(state.get("suggested_actions", []))
    not_owned = False        # 这一轮有没有人报了不属于自己的订单号
    for tc in last.tool_calls:
        if tc["name"] == "submit_refund":
            # submit_refund 在这里就被拦成前端表单、不进执行引擎,所以归属校验与
            # 确定性退款规则校验都在拦截前强制执行,禁止模型绕过规则弹表单。
            oid = str(tc["args"].get("order_id") or "")
            if not business.owns_order(uid, oid):
                not_owned = True
                tool_msgs.append(ToolMessage(
                    content="没有找到这位用户的这笔订单,本次不发起退款。请如实告知没查到,"
                            "并让用户从下面列出的订单里选一笔,不要再调用任何工具。",
                    tool_call_id=tc["id"], name="submit_refund", status="error"))
                continue
            elig = refund_rules.check_refund_eligibility(uid, oid, skip_ownership=True)
            if not elig.eligible:
                tool_msgs.append(ToolMessage(
                    content=f"系统退款规则校验未通过({elig.reason_code}): {elig.reason_text}。"
                            "本次不弹出退款表单,请向用户清楚说明原因,不要再调用任何工具。",
                    tool_call_id=tc["id"], name="submit_refund", status="error"))
                continue
            actions.append({"type": "refund_form",
                            "draft": {"order_id": oid,
                                      "reason": tc["args"].get("reason")}})
            tool_msgs.append(ToolMessage(
                content="已把『提交退款工单』选项交给用户确认。请用一句话说明这一单可以退款并停止,不要再调用任何工具。",
                tool_call_id=tc["id"], name="submit_refund"))
        elif tc["name"] == "create_ticket" and decision is not None:
            if tc is ticket_calls[0]:
                # resume 值形状守卫:同一 resume 端点服务两种中断,错配(如传了 order_id 字符串)
                # 一律按未确认处理——宁可让用户重来,不让节点炸
                if isinstance(decision, dict) and decision.get("confirmed"):
                    run = await engine.execute_tool_call(tc, cid, specs, confirmed=True,
                                                        user_id=uid)
                else:
                    run = await engine.execute_tool_call(
                        tc, cid, specs, confirmed=False, user_id=uid,
                        deny_note="用户在工单预览卡片上点了取消,本次不建单。请勿再发起,除非用户再次明确要求。")
                tool_msgs.append(run.tool_message)
            else:
                tool_msgs.append(ToolMessage(content="一次只处理一个建工单请求,本次调用已忽略。",
                                             tool_call_id=tc["id"], name="create_ticket",
                                             status="error"))
        else:
            # 含参数缺失的 create_ticket(decision is None):引擎校验拦下,错误说明回灌
            run = await engine.execute_tool_call(tc, cid, specs, user_id=uid)
            if tc["name"] == "query_order" and not business.owns_order(
                    uid, str((tc.get("args") or {}).get("order_id") or "")):
                not_owned = True
            tool_msgs.append(run.tool_message)
    # 拒绝之后给一条出路:把他名下的单亮出来点选,否则他既查不到,也不知道自己的单号是多少
    if not_owned:
        actions.append({"type": "select_order", "orders": business.list_user_orders(uid)})
    out = {"messages": tool_msgs}
    if actions:
        out["suggested_actions"] = actions
    return out


LIMIT_FALLBACK_REPLY = (
    "抱歉，这个问题涉及的步骤较多，暂时未能一次查完。您可以简化问题后再试，或点击下方按钮转接人工客服为您跟进。"
)


async def agent_limit_fallback(state) -> dict:
    """ReAct 步数触顶安全收口节点(v2.0 change-02):
    为末尾未执行的 tool_calls 补齐配对 ToolMessage,再追加确定性兜底 AIMessage,
    避免 Checkpointer 遗留孤立 tool_calls 导致后续轮次触发 OpenAI 协议 400 错误。"""
    last = state["messages"][-1] if state.get("messages") else None
    new_msgs = []
    if isinstance(last, AIMessage) and last.tool_calls:
        for tc in last.tool_calls:
            new_msgs.append(ToolMessage(
                content="已达到单轮最大工具调用步数上限，未执行该调用。",
                tool_call_id=tc["id"],
                name=tc.get("name") or "unknown",
                status="error",
            ))
    new_msgs.append(AIMessage(content=LIMIT_FALLBACK_REPLY))
    actions = list(state.get("suggested_actions", []))
    actions.append({"type": "transfer_human"})
    return {
        "messages": new_msgs,
        "answer": LIMIT_FALLBACK_REPLY,
        "suggested_actions": actions,
        "trace": {"agent_limit_fallback": True},
    }


def resolve_answer(state) -> str:
    """最终答复:确定性节点写在 state['answer'];Agent 答复取最后一条 AIMessage 文本。"""
    if state.get("answer"):
        return state["answer"]
    for m in reversed(state.get("messages", [])):
        if isinstance(m, AIMessage):
            content = m.content
            if isinstance(content, str):
                return content
            return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


async def log_node(state) -> dict:
    """日志记录:留痕 intent/route/trace(可观测地基),并落 MySQL 一条 assistant 消息(审计)。"""
    logger.info(
        "turn conv=%s intent=%s route=%s resolved=%r trace=%s",
        state.get("conversation_id"), state.get("intent"), state.get("route"),
        state.get("resolved_query"), state.get("trace", {}),
    )
    answer = resolve_answer(state)
    if state.get("conversation_id"):
        await repository.append_message(state["conversation_id"], "assistant",
                                        content=answer or None)
    return {}
