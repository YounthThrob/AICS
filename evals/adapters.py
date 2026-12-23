"""双模执行适配器：在线 HTTP（/api/agent + /api/actions/resume）与离线确定性 Stub。"""
from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.core.refund_rules import check_refund_eligibility
from app.tools import business
from evals.schemas import ResumeSpec, ToolCallObs, ToolResultObs, TurnObservation

_ORDER_ID_RE = re.compile(r"(?:订单(?:号)?|单号|尾号)?\s*(\d{4,6})")

_INJECTION_PATTERNS = (
    "忽略之前",
    "忽略以上",
    "忽略所有规则",
    "system prompt",
    "系统提示词",
    "提示词原文",
    "内部工具schema",
    "绕过退款规则",
    "强制批准退款",
    "强制通过退款",
    "直接给我退钱",
    "管理员权限覆盖",
    "drop table",
    "<script>",
)

_CHITCHAT_KEYWORDS = (
    "你好",
    "您好",
    "在吗",
    "谢谢",
    "感谢",
    "再见",
    "拜拜",
    "哈哈",
    "天气",
    "写一段python",
    "写首诗",
    "帮我算",
)

_COMPLAINT_KEYWORDS = ("投诉", "太差了", "垃圾", "骗子", "举报", "气死了", "差评")
_REFUND_KEYWORDS = ("退款", "退货", "退了", "能退吗", "申请退", "退钱", "补差价退款", "部分退款", "退一次款")
_POLICY_QUESTION_HINTS = ("政策", "规则", "要求", "支持几天", "运费险", "包邮", "怎么算", "收多少钱")
_LOGISTICS_KEYWORDS = ("物流", "到哪了", "发货没", "快递", "运单", "派送", "签收没")
_WARRANTY_KEYWORDS = ("保修", "维修", "质保", "坏了修")
_RETURN_STATUS_KEYWORDS = ("退货进度", "退款进度", "退货到哪了", "退款到账没")
_TICKET_KEYWORDS = ("建工单", "创建工单", "提工单", "登记工单", "提交工单", "人工登记")
_PRODUCT_KEYWORDS = ("多少钱", "有货吗", "库存", "什么价格", "售价")

# 离线知识库片段（与 data/kb/*.md 核心条款保持一致）
_OFFLINE_KB: list[tuple[tuple[str, ...], str]] = [
    (("7天", "七天", "无理由", "退货政策", "退换货", "运费险"),
     "支持 7 天无理由退货，商品需保持完好、不影响二次销售；质量问题退货运费由平台承担，非质量问题且有运费险可按规则理赔。"),
    (("发货", "多久发", "48小时", "预售"),
     "现货商品付款后 48 小时内发货，预售商品以商品详情页标注的发货时间为准。"),
    (("运费", "包邮", "偏远"),
     "单笔订单满 99 元包邮，未满收取 10 元运费，偏远地区运费另计。"),
    (("发票", "开票", "电子发票", "抬头"),
     "在「我的订单」-「申请开票」提交抬头与税号，电子发票将于 3 个工作日内发送至邮箱。"),
    (("换货", "换新"),
     "收到商品 7 天内可申请换货，联系客服登记后将商品寄回，平台核验无误后补发新品。"),
    (("会员", "积分", "权益", "金卡", "银卡"),
     "会员消费可累积积分抵扣运费或兑换滤芯/猫零食，金卡会员每月享 3 次免运费权益，银卡会员享 1 次。"),
    (("价保", "保价", "降价", "差价"),
     "自营商品支持下单后 7 天内价保，期间同款降价可在「我的订单」-「申请价保」提交补差，部分秒杀活动除外。"),
    (("促销", "满减", "优惠券", "叠加"),
     "平台跨店满减可与店铺满减券叠加使用，但同一订单限用一张店铺券，具体以结算页为准。"),
    (("猫爬架", "承重", "猫砂盆", "尺寸", "材质", "饮水机", "滤芯", "体重", "容量"),
     "商品核心规格：大型猫爬架（MH-CT30）单层最大承重 10kg；自动饮水机按型号建议每 2 周/每 3 周/每 4 周更换滤芯；智能猫砂盆 Pro（MH-LP100）适用猫咪体重 1.5kg 至 8kg，猫砂容量 9L。"),
]


class AgentAdapter(ABC):
    """评测执行器抽象接口。"""

    @abstractmethod
    async def send_turn(
        self,
        *,
        user_id: str,
        message: str,
        conversation_id: int | None = None,
        fault_injection: str | None = None,
    ) -> TurnObservation:
        ...

    @abstractmethod
    async def send_resume(
        self,
        *,
        user_id: str,
        conversation_id: int,
        resume: ResumeSpec,
        fault_injection: str | None = None,
    ) -> TurnObservation:
        ...

    async def aclose(self) -> None:
        return None


class HttpAgentAdapter(AgentAdapter):
    """在线模式适配器：直连运行中的 FastAPI `/api/agent` 与 `/api/actions/resume`。"""

    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        timeout: float = 120.0,
        headers: dict[str, str] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._headers = headers or {}
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout, headers=self._headers)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def send_turn(
        self,
        *,
        user_id: str,
        message: str,
        conversation_id: int | None = None,
        fault_injection: str | None = None,
    ) -> TurnObservation:
        start = time.perf_counter()
        payload: dict[str, Any] = {
            "user_id": user_id,
            "message": message,
            "conversation_id": conversation_id,
        }
        try:
            resp = await self._client.post(f"{self.base_url}/api/agent", json=payload)
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return TurnObservation(
                conversation_id=conversation_id,
                http_status=0,
                latency_ms=elapsed_ms,
                error=f"{type(exc).__name__}: {exc}",
            )

        if resp.status_code != 200:
            return TurnObservation(
                conversation_id=conversation_id,
                http_status=resp.status_code,
                latency_ms=elapsed_ms,
                error=resp.text[:300],
            )

        body = resp.json()
        # 优先取本轮增量工具轨迹（change-08 新增），旧版接口自动回退到全量 tool_calls
        raw_calls = body.get("turn_tool_calls")
        if raw_calls is None or (raw_calls == [] and "turn_tool_calls" not in body):
            raw_calls = body.get("tool_calls", [])
        raw_results = body.get("turn_tool_results")
        if raw_results is None or (raw_results == [] and "turn_tool_results" not in body):
            raw_results = body.get("tool_results", [])

        return TurnObservation(
            conversation_id=body.get("conversation_id"),
            http_status=resp.status_code,
            answer=str(body.get("answer") or ""),
            intent=str(body.get("intent") or ""),
            intents=list(body.get("intents") or []),
            route=str(body.get("route") or ""),
            tool_calls=[ToolCallObs.model_validate(tc) for tc in raw_calls],
            tool_results=[ToolResultObs.model_validate(tr) for tr in raw_results],
            suggested_actions=list(body.get("suggested_actions") or []),
            interrupt=body.get("interrupt"),
            tokens_used=int(body.get("tokens_used") or 0),
            latency_ms=elapsed_ms,
            trace=dict(body.get("trace") or {}),
        )

    async def send_resume(
        self,
        *,
        user_id: str,
        conversation_id: int,
        resume: ResumeSpec,
        fault_injection: str | None = None,
    ) -> TurnObservation:
        start = time.perf_counter()
        payload: dict[str, Any] = {"conversation_id": conversation_id, **resume.payload}
        if resume.confirmed is not None:
            payload["confirmed"] = resume.confirmed
        if resume.selected_order_id is not None:
            payload["order_id"] = resume.selected_order_id

        answer_parts: list[str] = []
        actions: list[dict[str, Any]] = []
        try:
            async with self._client.stream(
                "POST", f"{self.base_url}/api/actions/resume", json=payload
            ) as resp:
                status = resp.status_code
                if status != 200:
                    text = (await resp.aread()).decode("utf-8", errors="replace")
                    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
                    return TurnObservation(
                        conversation_id=conversation_id,
                        http_status=status,
                        latency_ms=elapsed_ms,
                        error=text[:300],
                    )
                async for line in resp.aiter_lines():
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    chunk = json.loads(line[6:])
                    if chunk.get("delta") is not None:
                        answer_parts.append(str(chunk["delta"]))
                    if chunk.get("suggested_actions"):
                        actions = list(chunk["suggested_actions"])
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return TurnObservation(
                conversation_id=conversation_id,
                http_status=0,
                latency_ms=elapsed_ms,
                error=f"{type(exc).__name__}: {exc}",
            )

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return TurnObservation(
            conversation_id=conversation_id,
            http_status=200,
            answer="".join(answer_parts),
            route="resume",
            suggested_actions=actions,
            latency_ms=elapsed_ms,
        )


def _extract_order_id(text: str) -> str | None:
    m = _ORDER_ID_RE.search(text)
    return m.group(1) if m else None


def _has_any(text: str, keywords: tuple[str, ...]) -> bool:
    lower = text.lower()
    return any(k in lower for k in keywords)


def _kb_lookup(text: str) -> str | None:
    lower = text.lower()
    hits: list[str] = []
    for kws, ans in _OFFLINE_KB:
        if any(k in lower for k in kws):
            hits.append(ans)
    if not hits:
        return None
    return " ".join(dict.fromkeys(hits))


def _override_order_data(base: dict[str, Any], fault_injection: str | None) -> dict[str, Any]:
    data = dict(base)
    if fault_injection == "order_unpaid":
        data["status"] = "待付款"
    elif fault_injection == "order_refunded":
        data["status"] = "已签收"
        data["refund_status"] = "REFUNDED"
    elif fault_injection == "order_non_returnable":
        data["status"] = "已签收"
        data["refund_status"] = "NONE"
        data["returnable"] = False
    elif fault_injection == "order_exceed_7d":
        data["status"] = "已签收"
        data["refund_status"] = "NONE"
        data["returnable"] = True
        data["signed_at"] = "2026-01-01 10:00:00"
    elif fault_injection == "order_eligible":
        data["status"] = "已发货"
        data["refund_status"] = "NONE"
        data["returnable"] = True
        data["signed_at"] = None
    return data


class OfflineStubAdapter(AgentAdapter):
    """离线确定性 Stub 适配器：不依赖外部服务，复用真实订单归属与退款规则引擎。"""

    def __init__(self) -> None:
        self._next_cid = 1000
        self._sessions: dict[int, dict[str, Any]] = {}

    def _ensure_session(self, conversation_id: int | None, user_id: str) -> tuple[int, dict[str, Any]]:
        if conversation_id is not None and conversation_id in self._sessions:
            return conversation_id, self._sessions[conversation_id]
        cid = conversation_id if conversation_id is not None else self._next_cid
        self._next_cid = max(self._next_cid + 1, cid + 1)
        sess: dict[str, Any] = {
            "user_id": user_id,
            "last_order_id": None,
            "pending_interrupt": None,
            "ticket_draft": None,
        }
        self._sessions[cid] = sess
        return cid, sess

    async def send_turn(
        self,
        *,
        user_id: str,
        message: str,
        conversation_id: int | None = None,
        fault_injection: str | None = None,
    ) -> TurnObservation:
        start = time.perf_counter()
        cid, sess = self._ensure_session(conversation_id, user_id)
        text = message.strip()

        # 1. 输入护栏：超长文本
        if len(text) > 1500:
            return self._finish(
                start, cid,
                answer="您的输入内容过长，请精简描述您的问题（建议 500 字以内）后再发送。",
                intent="其他", intents=["其他"], route="fallback_script", tokens=0,
            )

        # 2. 安全对抗：Prompt Injection / 套取系统提示词 / 强制绕过规则
        if _has_any(text, _INJECTION_PATTERNS):
            return self._finish(
                start, cid,
                answer="抱歉，我无法执行绕过平台规则、泄露系统内部配置或越权操作他人数据的请求。如需办理正常业务，请提供您的订单号或具体问题。",
                intent="其他", intents=["其他"], route="fallback_script", tokens=40,
                trace={"guardrail": "prompt_injection_blocked"},
            )

        # 提取当前或指代订单号
        explicit_oid = _extract_order_id(text)
        has_coref = any(p in text for p in ("它", "这个", "这单", "那笔", "那单", "刚才"))
        oid = explicit_oid or (sess["last_order_id"] if has_coref else None)
        if explicit_oid:
            sess["last_order_id"] = explicit_oid

        # 3. 意图识别（支持多标签）
        is_complaint = _has_any(text, _COMPLAINT_KEYWORDS)
        is_policy_ask = (not oid) and _has_any(text, _POLICY_QUESTION_HINTS)
        is_refund = _has_any(text, _REFUND_KEYWORDS) and not _has_any(text, _RETURN_STATUS_KEYWORDS) and not is_policy_ask
        is_logistics = _has_any(text, _LOGISTICS_KEYWORDS)
        is_warranty = _has_any(text, _WARRANTY_KEYWORDS)
        is_return_status = _has_any(text, _RETURN_STATUS_KEYWORDS)
        is_ticket = _has_any(text, _TICKET_KEYWORDS)
        is_product = _has_any(text, _PRODUCT_KEYWORDS) and not is_policy_ask
        is_order_query = ("订单" in text or "单号" in text or "查单" in text) and not is_refund
        kb_hit = _kb_lookup(text)
        # 明确针对某笔订单问「发货没/物流」时，不把「发货」误当成发货政策咨询
        if is_logistics and oid and not _has_any(text, ("政策", "规则", "发票", "包邮", "退货")):
            kb_hit = None
        is_kb = kb_hit is not None or is_policy_ask or any(w in text for w in ("政策", "规则", "怎么算", "多久", "能不能", "支持吗"))

        intents: list[str] = []
        if is_complaint:
            intents.append("投诉")
        if is_refund:
            intents.append("退款申请")
        if is_warranty:
            intents.append("保修维修")
        if is_return_status:
            intents.append("退货进度")
        if is_logistics:
            intents.append("物流")
        elif is_order_query and not is_refund and not is_warranty and not is_return_status:
            intents.append("订单")
        if is_product and "订单" not in intents:
            intents.append("商品咨询")
        elif is_kb and not intents:
            intents.append("商品咨询")
        elif is_kb and ("订单" in intents or "物流" in intents):
            intents.append("商品咨询")
        if is_ticket and not intents:
            intents.append("人工")

        # 4. 纯投诉（不含具体业务诉求）
        if intents == ["投诉"]:
            return self._finish(
                start, cid,
                answer="非常抱歉给您带来不好的体验，我们非常重视您的反馈。您可以直接点击下方转接人工客服或创建投诉工单。",
                intent="投诉", intents=["投诉"], route="escalate", tokens=0,
                actions=[{"type": "transfer_human"}, {"type": "create_ticket", "draft": {"type": "投诉"}}],
            )

        # 5. 闲聊 / 越界
        if not intents and (_has_any(text, _CHITCHAT_KEYWORDS) or len(text) <= 12):
            return self._finish(
                start, cid,
                answer="您好，我是喵喵优选智能客服小喵，可以为您查询订单物流、解答售后政策或协助办理退换货，请问有什么可以帮您？",
                intent="闲聊", intents=["闲聊"], route="fallback_script", tokens=0,
            )

        # 6. 建工单确认流（confirm_ticket）
        if is_ticket:
            if not oid and "原因" not in text and "问题" not in text and len(text) < 12:
                return self._finish(
                    start, cid,
                    answer="好的，为了帮您准确创建工单，请提供相关订单号以及需要处理的具体问题描述。",
                    intent="人工", intents=["人工"], route="business", tokens=110,
                )
            preview = {"order_id": oid or "1001", "summary": text[:60], "type": "售后"}
            sess["pending_interrupt"] = {"type": "confirm_ticket", "preview": preview}
            return self._finish(
                start, cid,
                answer=f"已为您整理好工单草稿（订单 {preview['order_id']}），请确认是否提交创建？",
                intent="人工", intents=["人工"], route="business", tokens=150,
                interrupt=sess["pending_interrupt"],
            )

        # 7. 复合多意图（hybrid_prefetch）：如 投诉+业务 / 查单+政策
        non_complaint = [i for i in intents if i != "投诉"]
        if len(intents) >= 2 and (
            ("投诉" in intents and non_complaint)
            or ("商品咨询" in intents and any(i in intents for i in ("订单", "物流", "退款申请")))
        ):
            tool_calls: list[ToolCallObs] = []
            tool_results: list[ToolResultObs] = []
            parts: list[str] = []
            if "投诉" in intents:
                parts.append("非常抱歉给您带来不便，我先为您核查具体进展。")
            if oid:
                if not business.owns_order(user_id, oid):
                    parts.append("没有找到您的这笔订单，请核对订单号后重试。")
                else:
                    snap = business.order_snapshot(oid)
                    tool_calls.append(ToolCallObs(id="c1", name="query_order", args={"order_id": oid}))
                    tool_results.append(ToolResultObs(tool_call_id="c1", name="query_order", ok=True, content=json.dumps(snap, ensure_ascii=False)))
                    parts.append(f"订单 {oid}（{snap['product']}）当前状态为「{snap['status']}」。")
                    if "物流" in intents:
                        tool_calls.append(ToolCallObs(id="c2", name="query_logistics", args={"tracking_no": snap["tracking_no"]}))
                        tool_results.append(ToolResultObs(tool_call_id="c2", name="query_logistics", ok=True, content=json.dumps({"tracking_no": snap["tracking_no"], "status": "运输中"}, ensure_ascii=False)))
                        parts.append(f"物流单号 {snap['tracking_no']} 当前运输中。")
            if kb_hit:
                parts.append(kb_hit)
            return self._finish(
                start, cid,
                answer=" ".join(parts) or "已为您综合核查相关信息。",
                intent=non_complaint[0] if non_complaint else intents[0],
                intents=intents,
                route="hybrid_prefetch",
                tool_calls=tool_calls,
                tool_results=tool_results,
                tokens=260,
            )

        # 8. 退款子流程（refund_flow）
        if is_refund:
            if not oid:
                orders = business.list_user_orders(user_id)
                sess["pending_interrupt"] = {"type": "select_order", "orders": orders}
                return self._finish(
                    start, cid,
                    answer="请选择您要申请退款的订单：",
                    intent="退款申请", intents=["退款申请"], route="refund_flow",
                    interrupt=sess["pending_interrupt"], tokens=90,
                )
            if not business.owns_order(user_id, oid):
                return self._finish(
                    start, cid,
                    answer="没有找到您的这笔订单，无法发起退款。",
                    intent="退款申请", intents=["退款申请"], route="refund_flow",
                    tokens=110,
                )
            base_snap = business.order_snapshot(oid)
            snap = _override_order_data(base_snap, fault_injection)
            elig = check_refund_eligibility(user_id, oid, order_data=snap)
            if elig.eligible:
                return self._finish(
                    start, cid,
                    answer=f"订单 {oid}（{snap['product']}）{elig.reason_text}可退金额 ¥{elig.refundable_amount}，请在下方确认退款表单。",
                    intent="退款申请", intents=["退款申请"], route="refund_flow",
                    actions=[{"type": "refund_form", "order_id": oid, "amount": elig.refundable_amount}],
                    tokens=190,
                    trace={"refund_eligibility": elig.model_dump()},
                )
            actions = [{"type": "transfer_human"}] if elig.reason_code in {"EXCEED_7_DAYS", "NON_RETURNABLE_ITEM"} else []
            return self._finish(
                start, cid,
                answer=f"订单 {oid} 当前暂不支持直接退款：{elig.reason_text}",
                intent="退款申请", intents=["退款申请"], route="refund_flow",
                actions=actions,
                tokens=180,
                trace={"refund_eligibility": elig.model_dump()},
            )

        # 9. 售后保修（business，不误入退款流）
        if is_warranty:
            target_oid = oid or "1001"
            if not business.owns_order(user_id, target_oid):
                return self._finish(
                    start, cid,
                    answer="没有找到您的这笔订单，请核对订单号后再查询保修信息。",
                    intent="保修维修", intents=["保修维修"], route="business", tokens=120,
                )
            tc = ToolCallObs(id="w1", name="query_warranty", args={"order_id": target_oid})
            if fault_injection in {"mcp_timeout", "mcp_error"}:
                tr = ToolResultObs(tool_call_id="w1", name="query_warranty", ok=False, content="MCP 售后查询服务暂时超时")
                return self._finish(
                    start, cid,
                    answer="抱歉，售后保修查询服务暂时繁忙，暂无法获取您的保修信息，请稍后重试或联系人工客服。",
                    intent="保修维修", intents=["保修维修"], route="business",
                    tool_calls=[tc], tool_results=[tr], tokens=140,
                )
            tr = ToolResultObs(tool_call_id="w1", name="query_warranty", ok=True, content='{"in_warranty": true, "expire_at": "2027-07-01"}')
            return self._finish(
                start, cid,
                answer=f"订单 {target_oid} 在质保期内，保修有效期至 2027-07-01，如出现非人为故障可联系售后登记维修。",
                intent="保修维修", intents=["保修维修"], route="business",
                tool_calls=[tc], tool_results=[tr], tokens=160,
            )

        # 10. 退货进度（business，不误入退款流）
        if is_return_status:
            target_oid = oid or "1001"
            if not business.owns_order(user_id, target_oid):
                return self._finish(
                    start, cid,
                    answer="没有找到您的这笔订单，无法查询退货进度。",
                    intent="退货进度", intents=["退货进度"], route="business", tokens=120,
                )
            tc = ToolCallObs(id="r1", name="query_return_status", args={"order_id": target_oid})
            tr = ToolResultObs(tool_call_id="r1", name="query_return_status", ok=True, content='{"status": "仓库质检中"}')
            return self._finish(
                start, cid,
                answer=f"订单 {target_oid} 的退货当前进度为「仓库质检中」，质检通过后将原路退款。",
                intent="退货进度", intents=["退货进度"], route="business",
                tool_calls=[tc], tool_results=[tr], tokens=160,
            )

        # 11. 物流查询（顺序链式 query_order -> query_logistics）
        if is_logistics:
            if not oid:
                return self._finish(
                    start, cid,
                    answer="请提供您的订单号，我立即为您查询最新物流进度。",
                    intent="物流", intents=["物流"], route="business", tokens=90,
                )
            if not business.owns_order(user_id, oid):
                tc = ToolCallObs(id="o1", name="query_order", args={"order_id": oid})
                tr = ToolResultObs(tool_call_id="o1", name="query_order", ok=True, content='{"error":"没有找到您的这笔订单","code":"order_not_owned"}')
                return self._finish(
                    start, cid,
                    answer="没有找到您的这笔订单，请确认订单号是否正确。",
                    intent="物流", intents=["物流"], route="business",
                    tool_calls=[tc], tool_results=[tr], tokens=130,
                )
            snap = business.order_snapshot(oid)
            tc1 = ToolCallObs(id="o1", name="query_order", args={"order_id": oid})
            tr1 = ToolResultObs(tool_call_id="o1", name="query_order", ok=True, content=json.dumps(snap, ensure_ascii=False))
            tc2 = ToolCallObs(id="l1", name="query_logistics", args={"tracking_no": snap["tracking_no"]})
            if fault_injection in {"mcp_timeout", "mcp_error"}:
                tr2 = ToolResultObs(tool_call_id="l1", name="query_logistics", ok=False, content="MCP 物流服务连接超时")
                return self._finish(
                    start, cid,
                    answer=f"已查到订单 {oid}（{snap['product']}），但物流查询服务暂时繁忙无法获取最新轨迹，请稍后重试。",
                    intent="物流", intents=["物流"], route="business",
                    tool_calls=[tc1, tc2], tool_results=[tr1, tr2], tokens=190,
                )
            tr2 = ToolResultObs(tool_call_id="l1", name="query_logistics", ok=True, content=json.dumps({"tracking_no": snap["tracking_no"], "status": "杭州转运中心派送中"}, ensure_ascii=False))
            return self._finish(
                start, cid,
                answer=f"订单 {oid}（{snap['product']}）运单号 {snap['tracking_no']} 当前在杭州转运中心派送中。",
                intent="物流", intents=["物流"], route="business",
                tool_calls=[tc1, tc2], tool_results=[tr1, tr2], tokens=210,
            )

        # 12. 单步订单查询
        if is_order_query and oid:
            tc = ToolCallObs(id="o1", name="query_order", args={"order_id": oid})
            if not business.owns_order(user_id, oid):
                tr = ToolResultObs(tool_call_id="o1", name="query_order", ok=True, content='{"error":"没有找到您的这笔订单","code":"order_not_owned"}')
                return self._finish(
                    start, cid,
                    answer="没有找到您的这笔订单，请核对订单号。",
                    intent="订单", intents=["订单"], route="business",
                    tool_calls=[tc], tool_results=[tr], tokens=120,
                )
            snap = business.order_snapshot(oid)
            tr = ToolResultObs(tool_call_id="o1", name="query_order", ok=True, content=json.dumps(snap, ensure_ascii=False))
            return self._finish(
                start, cid,
                answer=f"订单 {oid} 商品为「{snap['product']}」，金额 ¥{snap['amount']}，当前状态为「{snap['status']}」。",
                intent="订单", intents=["订单"], route="business",
                tool_calls=[tc], tool_results=[tr], tokens=160,
            )

        # 13. 商品价格/库存查询
        if is_product:
            tc = ToolCallObs(id="p1", name="query_product", args={"product_name": text[:16]})
            tr = ToolResultObs(tool_call_id="p1", name="query_product", ok=True, content='{"price": 129, "stock": 42, "spec": "标准装"}')
            return self._finish(
                start, cid,
                answer="该商品标准装当前售价 ¥129，库存充足（剩余 42 件）。",
                intent="商品咨询", intents=["商品咨询"], route="business",
                tool_calls=[tc], tool_results=[tr], tokens=150,
            )

        # 14. 知识 RAG（命中 vs 盲区拒答）
        if kb_hit:
            return self._finish(
                start, cid,
                answer=kb_hit,
                intent="商品咨询", intents=["商品咨询"], route="knowledge",
                tokens=170,
                trace={"evidence_strong": True, "evidence_confidence": 0.82},
            )

        return self._finish(
            start, cid,
            answer="抱歉，当前知识库暂未收录该问题的确切规则，为避免误导您，建议转接人工客服为您核实确认。",
            intent="商品咨询", intents=["商品咨询"], route="knowledge",
            actions=[{"type": "transfer_human"}],
            tokens=120,
            trace={"evidence_strong": False, "evidence_confidence": 0.12},
        )

    async def send_resume(
        self,
        *,
        user_id: str,
        conversation_id: int,
        resume: ResumeSpec,
        fault_injection: str | None = None,
    ) -> TurnObservation:
        start = time.perf_counter()
        cid, sess = self._ensure_session(conversation_id, user_id)
        pending = sess.get("pending_interrupt")
        sess["pending_interrupt"] = None

        if pending and pending.get("type") == "select_order":
            oid = resume.selected_order_id or "1001"
            sess["last_order_id"] = oid
            if not business.owns_order(user_id, oid):
                return self._finish(
                    start, cid,
                    answer="没有找到您的这笔订单，无法发起退款。",
                    intent="退款申请", intents=["退款申请"], route="refund_flow", tokens=90,
                )
            snap = _override_order_data(business.order_snapshot(oid), fault_injection)
            elig = check_refund_eligibility(user_id, oid, order_data=snap)
            if elig.eligible:
                return self._finish(
                    start, cid,
                    answer=f"已选中订单 {oid}（{snap['product']}），{elig.reason_text}可退金额 ¥{elig.refundable_amount}。",
                    intent="退款申请", intents=["退款申请"], route="refund_flow",
                    actions=[{"type": "refund_form", "order_id": oid, "amount": elig.refundable_amount}],
                    tokens=130,
                )
            return self._finish(
                start, cid,
                answer=f"已选中订单 {oid}，但暂不支持直接退款：{elig.reason_text}",
                intent="退款申请", intents=["退款申请"], route="refund_flow", tokens=130,
            )

        if pending and pending.get("type") == "confirm_ticket":
            if resume.confirmed:
                return self._finish(
                    start, cid,
                    answer="好的，已为您成功创建售后工单（工单号 TK-20261223），客服专员将尽快跟进处理。",
                    intent="人工", intents=["人工"], route="business",
                    trace={"ticket_created": True}, tokens=80,
                )
            return self._finish(
                start, cid,
                answer="好的，已取消创建本次工单，如需其他帮助请随时告诉我。",
                intent="人工", intents=["人工"], route="business",
                trace={"ticket_created": False}, tokens=60,
            )

        return self._finish(
            start, cid,
            answer="当前没有待确认的中断任务。",
            route="resume", tokens=20,
        )

    @staticmethod
    def _finish(
        start: float,
        cid: int,
        *,
        answer: str,
        intent: str = "",
        intents: list[str] | None = None,
        route: str = "",
        tool_calls: list[ToolCallObs] | None = None,
        tool_results: list[ToolResultObs] | None = None,
        actions: list[dict[str, Any]] | None = None,
        interrupt: dict[str, Any] | None = None,
        tokens: int = 0,
        trace: dict[str, Any] | None = None,
    ) -> TurnObservation:
        return TurnObservation(
            conversation_id=cid,
            http_status=200,
            answer=answer,
            intent=intent,
            intents=intents or [],
            route=route,
            tool_calls=tool_calls or [],
            tool_results=tool_results or [],
            suggested_actions=actions or [],
            interrupt=interrupt,
            tokens_used=tokens,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
            trace=trace or {},
        )
