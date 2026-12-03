# Design: 多意图混合路由与统一检索口径

## 1. 单次多标签前置分析 (`analyze_turn`)
输入：`query` + `history_text`（摘要行 + 最近滑窗）。
- **快路径（可选开启 `CLASSIFIER_FASTPATH_ENABLED=true`）**：若无历史指代词且本地 ONNX 分类器（`:8110`）给出高置信单一简单意图（如纯闲聊），直接产出结构化分析结果，节省 1 次 LLM 调用。
- **标准路径**：单次结构化 LLM 调用输出 `TurnAnalysis`：
  ```python
  class TurnAnalysis(BaseModel):
      resolved_query: str
      intents: list[Literal[
          "物流", "订单", "商品咨询", "退款申请", "退货进度",
          "保修维修", "投诉", "人工", "闲聊", "其他"
      ]]
      primary_intent: str
      high_emotion: bool = False
      expanded_keywords: list[str] = []
  ```
- 将原来的 `"售后"` 与 `"退款退货"` 明确拆分为 `"退款申请"`、`"退货进度"`、`"保修维修"` 三类，彻底消除路由歧义。

## 2. 路由与并行预取策略
1. **确定性快出口**：
   - `intents == ["闲聊"]` 或 `intents == ["其他"]` → `script_reply`
   - `intents == ["投诉"]` 且 `high_emotion == True`（无任何业务意图）→ `complaint_reply`
2. **并行预取节点 `prefetch_context`**（进入 `main_agent` 之前）：
   - 若 `"退款申请"` in `intents` → 执行 `fetch_order`（含确定性资格校验）+ 政策检索；
   - 若 `"商品咨询"` in `intents` → 使用 `resolved_query` + `expanded_keywords` 执行统一检索 `search_with_gate`；
   - 若仅命中 `"商品咨询"` 且证据弱（闸门未通过）→ 路由至 `fallback_reply`（避免纯政策问题幻觉）；若为复合意图（如物流 + 商品咨询）且知识证据弱，则将“政策未查到请提示人工”的说明注入上下文，**继续执行物流查询，不中断整轮对话**；
   - 若 `high_emotion == True` 且含业务意图 → 注入安抚前缀指令，由 `main_agent` 先共情安抚再执行工具。
3. **统一收口**：所有业务路径汇聚到 `main_agent`，保留全部业务工具（`query_order`, `query_logistics`, `query_warranty`, `query_return_status`, `query_faq`, `create_ticket`, `submit_refund`）。

## 3. 统一检索闸门 (`retrieval.search_with_gate`)
收口 `retrieve_knowledge`、`query_faq`、`retrieve_policy` 三路调用：
- 均基于 `resolved_query`（不再丢弃消解结果）；
- 均执行四信号置信度评分（阈值 `settings.evidence_confidence_threshold = 0.26`）+ 可选语义自检；
- 无论哪条路径触发证据不足，均统一落 `low_confidence_questions` 池并附 Top-3 召回快照，供数据飞轮闭环消费。
