# Design: 确定性退款规则引擎与 ReAct 触顶安全收口

## 1. 确定性退款资格规则引擎 (`app/core/refund_rules.py`)
定义输出模型 `RefundEligibility`：
```python
class RefundEligibility(BaseModel):
    eligible: bool
    reason_code: Literal[
        "OK", "ORDER_NOT_OWNED", "UNPAID_CANCEL_ONLY",
        "ALREADY_REFUNDED", "EXCEED_7_DAYS", "NON_RETURNABLE_ITEM"
    ]
    reason_text: str
    refundable_amount: int = 0
```
判定顺序（全部由后端确定性代码执行，LLM 无权覆盖）：
1. 订单归属校验失败 → `ORDER_NOT_OWNED`。
2. `status == "待付款"` → `UNPAID_CANCEL_ONLY`（提示直接取消订单，不走售后退款）。
3. `refund_status in {"AUDITING", "RETURNING", "REFUNDED"}` → `ALREADY_REFUNDED`。
4. `returnable is False`（如定制/拆封卫生类商品）→ `NON_RETURNABLE_ITEM`。
5. `status == "已签收"` 且 `(now - signed_at).days > 7` → `EXCEED_7_DAYS`。
6. 其余（如已付款未发货、已发货、签收 7 天内可退商品）→ `OK`。

`fetch_order` 将 `eligibility.model_dump()` 写入 `state["refund_eligibility"]` 注入 `main_agent`；`main_agent` 仅负责结合政策证据向用户清晰解释；`agent_tools` 与 `/api/actions/create-refund` 双重校验证明 `eligible == True` 才允许弹出退款表单或落库。

## 2. 精准订单号提取
`_extract_order_id(text, user_orders)`：
1. 从 `text` 提取所有候选 4+ 位数字或 `MH\d+` 编号；
2. 优先返回命中 `user_orders` 中真实 `order_id` 的候选项；
3. 若未命中，再排除明显年份（如 `2020..2035` 紧跟“年/款”）后返回首个候选交由 `owns_order` 拦截并弹选单卡。

## 3. ReAct 触顶安全收口 (`agent_limit_fallback`)
修改 `should_continue(state)` 返回三态：
- `"continue"`：有 `tool_calls` 且 `steps < max_agent_steps` → `agent_tools`
- `"limit_reached"`：有 `tool_calls` 且 `steps >= max_agent_steps` → `agent_limit_fallback`
- `"stop"`：无 `tool_calls` → `log`

`agent_limit_fallback` 节点逻辑：
1. 遍历最后一条 `AIMessage.tool_calls`，为每个 `tool_call_id` 生成一条 `ToolMessage(status="error", content="已达到单轮最大工具调用步数上限，未执行该调用。")`，确保对话历史满足 OpenAI `assistant(tool_calls) → tool` 配对约束；
2. 写入一条确定性兜底 `AIMessage`（或调用一次不绑定工具的模型做收尾总结），随后进入 `log → END`。
