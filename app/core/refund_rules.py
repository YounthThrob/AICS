"""v2.0 确定性退款资格规则引擎 (change-02)。

规则归代码，解释归模型：
涉及资金与交易状态的退款资格判定由本模块确定性执行，LLM 只能依据本模块返回的结构化结论
结合政策条款向用户解释原因，严禁绕过规则引擎直接放行退款表单或落库。
"""
import datetime as dt
from typing import Literal

from pydantic import BaseModel

from app.tools import business

ReasonCode = Literal[
    "OK",
    "ORDER_NOT_OWNED",
    "UNPAID_CANCEL_ONLY",
    "ALREADY_REFUNDED",
    "EXCEED_7_DAYS",
    "NON_RETURNABLE_ITEM",
]

NO_REASON_RETURN_DAYS = 7


class RefundEligibility(BaseModel):
    eligible: bool
    reason_code: ReasonCode
    reason_text: str
    refundable_amount: int = 0


def _parse_datetime(raw: str | None) -> dt.datetime | None:
    if not raw:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(raw.strip(), fmt)
        except ValueError:
            continue
    try:
        return dt.datetime.fromisoformat(raw.strip())
    except ValueError:
        return None


def check_refund_eligibility(
    user_id: str,
    order_id: str,
    *,
    order_data: dict | None = None,
    now: dt.datetime | None = None,
    skip_ownership: bool = False,
) -> RefundEligibility:
    """按确定性交易规则校验订单是否可发起退款申请。"""
    oid = str(order_id or "").strip()
    if not skip_ownership and not business.owns_order(user_id, oid):
        return RefundEligibility(
            eligible=False,
            reason_code="ORDER_NOT_OWNED",
            reason_text="没有找到您名下的这笔订单，无法发起退款。",
            refundable_amount=0,
        )

    data = order_data if order_data is not None else business.order_snapshot(oid)
    status = data.get("status", "")
    amount = int(data.get("amount") or 0)
    refund_status = data.get("refund_status", "NONE")
    returnable = data.get("returnable", True)

    # 1. 待付款订单仅可取消，不走售后退款
    if status == "待付款":
        return RefundEligibility(
            eligible=False,
            reason_code="UNPAID_CANCEL_ONLY",
            reason_text="该订单当前为「待付款」状态，尚未支付成功，无需申请退款，请在订单详情页直接点击取消订单。",
            refundable_amount=0,
        )

    # 2. 已存在进行中或已完成的退款单，禁止重复申请
    if refund_status in {"AUDITING", "RETURNING", "REFUNDED"}:
        return RefundEligibility(
            eligible=False,
            reason_code="ALREADY_REFUNDED",
            reason_text=f"该订单已存在退款/退货记录（状态：{refund_status}），请勿重复提交申请。",
            refundable_amount=0,
        )

    # 3. 不可退商品（定制、拆封卫生类等）
    if returnable is False:
        return RefundEligibility(
            eligible=False,
            reason_code="NON_RETURNABLE_ITEM",
            reason_text="该商品属于不支持无理由退货的特殊品类，如存在质量问题建议联系人工客服核验处理。",
            refundable_amount=0,
        )

    # 4. 已签收且超过 7 天无理由期限
    if status == "已签收" and data.get("signed_at"):
        signed_dt = _parse_datetime(str(data["signed_at"]))
        ref_now = now or dt.datetime.now()
        if signed_dt is not None and (ref_now - signed_dt).days > NO_REASON_RETURN_DAYS:
            return RefundEligibility(
                eligible=False,
                reason_code="EXCEED_7_DAYS",
                reason_text=f"该订单签收时间（{data['signed_at']}）已超过 {NO_REASON_RETURN_DAYS} 天无理由退货期限，如属质量/保修问题可联系人工客服协助处理。",
                refundable_amount=0,
            )

    return RefundEligibility(
        eligible=True,
        reason_code="OK",
        reason_text="该订单满足平台退款申请条件，可以提交退款申请。",
        refundable_amount=amount,
    )
