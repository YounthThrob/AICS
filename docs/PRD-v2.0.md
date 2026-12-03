# MewHelp 智能客服 Agent v2.0 产品需求文档（PRD）

- **文档版本**：v2.0.0
- **创建日期**：2026-12-03
- **适用范围**：`e:\MewHelp\python`（FastAPI + LangGraph + MySQL + Milvus + MCP + ONNX 分类器）
- **开发模式**：OpenSpec + SDD（Spec-Driven Development）

---

## 1. 背景与目标

### 1.1 背景
MewHelp v1.0 完成了从纯对话、Function Calling、混合检索 RAG、LangGraph 编排、上下文管理、MCP 工具接入、Langfuse 观测飞轮到 ONNX 主题分类器的全链路教学实现。但在面向**真实生产落地电商智能客服**场景时，暴露出五大核心短板：

1. **安全与资损红线**：全站无认证鉴权、多处水平越权（IDOR）、公网暴露清库接口、退款资格全靠 LLM 软判定且无幂等、ReAct 步数触顶导致会话永久损坏、缺少内容安全护栏与脱敏。
2. **高并发与延迟瓶颈**：单机 SQLite Checkpointer 无法水平扩展且无会话并发锁；前置链路串行 4~5 次 LLM、检索串行循环、Milvus 单线程排队、每步 ReAct 串行拉取 MCP 清单；LLM/HTTP 缺少连接池、超时、降级与限流。
3. **业务路由与检索错配**：单意图 9 选 1 无法处理复合诉求；售后/查进度被强绑退款判定链；投诉一刀切堵死带情绪查业务；知识路丢弃 `resolved_query` 且三路检索置信度闸口径分裂。
4. **客服闭环缺失**：转人工仅为前端按钮，无 AI/人工会话托管状态机；工单字段单薄且无法查询进度。
5. **飞轮与运维债**：点踩无归因污染知识库；飞轮查重硬截断 200 条且驳回永不复活；知识缺有效期与双写一致性保障；Web 进程直跑 `make` 重任务；缺健康检查、结构化日志轮转与数据库迁移管理。

### 1.2 v2.0 核心目标
将 MewHelp 从“单机可演示的教学版”升级为**安全合规、多实例可扩展、低延迟、业务闭环的生产级智能客服 Agent**。

### 1.3 非目标（Non-Goals）
- 不在 v2.0 引入超过 30 个工具才需要的多 Agent Supervisor 复杂编排（保持“多标签轻路由 + 并行预取 + 统一 `main_agent`”）。
- 不在本阶段自研电商交易中台/ERP/OMS 系统，通过定义清晰的业务中台 Adapter 接口（支持真实 HTTP 实现与可切换测试 Stub）完成解耦。

---

## 2. 核心指标（SLI / SLO）

| 指标维度 | 指标项 | v1.0 现状 | v2.0 目标值 |
| :--- | :--- | :--- | :--- |
| **安全合规** | 越权（IDOR）/ 未鉴权访问漏洞 | 多处裸奔 | **0**（100% 路由鉴权 + 资源归属校验） |
| **安全合规** | 退款规则误放行率 | 依赖 LLM 软判定 | **0%**（确定性规则引擎硬兜底） |
| **稳定性** | ReAct 触顶导致会话损坏率 | 必现（400 错误） | **0%** |
| **性能延迟** | 首字延迟（TTFT, P95） | 6s ~ 10s+ | **≤ 2.0s**（快路径 ≤ 0.8s） |
| **性能延迟** | MCP 单节点故障对主链路影响 | 每步阻塞 20s | **≤ 50ms**（TTL 缓存 + 熔断降级） |
| **扩展性** | 水平扩展能力 | 单机 SQLite | 支持 **多副本无状态部署** + 会话级分布式锁 |
| **业务体验** | 复合诉求一次答全率 | 单意图截断 | **≥ 90%** |
| **飞轮质量** | 飞轮待审有效知识缺口占比 | 全量 👎 混入 | **≥ 75%**（反馈归因过滤） |

---

## 3. 角色定义与权限模型

| 角色 | 说明 | 权限范围 |
| :--- | :--- | :--- |
| **C端买家（Customer）** | 使用智能客服咨询商品、查单、查物流、申请售后/退款、提交工单与反馈的用户 | 仅可访问本人 `user_id` 关联的会话、订单、工单、退款与反馈接口 |
| **人工客服坐席（Agent / CSR）** | 处理转人工队列、接管 AI 会话、处理工单的客服人员 | 可查看被分配会话的上下文摘要、接管/归还托管权、更新工单状态 |
| **知识库运营人员（KB Operator）** | 维护 FAQ/政策文档、审核数据飞轮缺口、管理知识有效期的运营人员 | 可读写知识库、审核飞轮待审队列、查看主题分布与评估报告 |
| **平台运维/算法工程师（Platform/ML Ops）** | 管理服务部署、模型网关、异步队列、分类器训练与系统观测的工程师 | 可访问观测看板、触发受控异步任务队列、管理配置与健康探针 |

---

## 4. 功能需求总览（按演进阶段）

### Phase 1：安全止血、确定性交易与状态机安全（P0）
1. **统一认证、RBAC 与数据隔离（`change-01-auth-and-data-isolation`）**
   - 接入基于 JWT 的 C 端/B 端认证中间件，移除客户端可伪造 `user_id` 的信任逻辑。
   - 全链路资源归属校验：会话读写、`/api/actions/resume`、`/api/actions/create-refund`、以及内置与 MCP 售后/物流工具统一强制校验 `user_id` 归属。
   - 写接口（建工单、提交退款）强制校验 `Idempotency-Key` 幂等键防重放。
   - 彻底从 C 端 Web 服务剥离 `/api/jobs` 等危险 `make` 执行端点。
   - 增加输入/输出内容安全 Guardrails、PII 日志脱敏、Milvus Filter 表达式白名单/转义防注入。
2. **确定性退款规则引擎与安全 ReAct 收口（`change-02-deterministic-refund-and-safe-react`）**
   - 引入确定性退款资格校验服务 `check_refund_eligibility(user_id, order_id)`，依据订单状态机（待付款不可退、已退款不可重复退）、签收时间 `signed_at`（7 天无理由计算）、商品可退属性返回结构化结论（可退/不可退/原因码/可退金额）。
   - 修复订单号提取正则，避免误抓年份/商品型号数字（结合订单号前缀或用户历史订单集合匹配）。
   - 修复 ReAct 达到 `max_agent_steps` 触顶逻辑：增加收口节点补齐未执行 `tool_calls` 的 `ToolMessage` 并生成安全兜底回复，杜绝会话永久损坏。

### Phase 2：多意图混合路由、高并发扩展与网关治理（P1）
3. **多意图混合路由与统一检索口径（`change-03-multi-intent-hybrid-routing`）**
   - 将串行的指代消解 + 意图分类 + Query 改写合并为一次结构化多标签分析（输出 `resolved_query`、`intents[]`、`primary_intent`、`high_emotion`）。
   - 接入 ch10 本地 ONNX 分类器作为低延迟快路径（高置信单一简单意图免 LLM 路由）。
   - 拆分“退款申请”与“保修/退货进度查询”路由；区分“纯投诉”与“带情绪业务诉求”（后者先共情安抚再执行查单/物流工具）。
   - 改为“按标签并行预取 + 统一 `main_agent` 收口”，支持单轮复合诉求完整回复。
   - 修复 `retrieve_knowledge` 丢失 `resolved_query` 的缺陷；统一 `retrieve_knowledge`、`query_faq`、`retrieve_policy` 三路的四信号置信度闸（0.26）与低置信落池口径。
4. **多实例扩展、并发检索与 LLM/MCP 网关治理（`change-04-scalable-runtime-and-llm-gateway`）**
   - Checkpointer 抽象可插拔，生产切换为 Postgres/Redis Checkpointer；引入 Redis 会话级分布式锁，并定义 `interrupt` 挂起态收到新文本消息的重入/取消策略。
   - 多子句检索与退款多 Query 检索改为 `asyncio.gather` 并发；Milvus 切换为 `AsyncMilvusClient` 解除单线程瓶颈。
   - MCP 工具清单改为启动预热 + 后台 TTL 定时刷新 + 熔断降级，热路径零同步探测。
   - 封装统一 LLM/Embedding/Rerank 客户端层：复用 `httpx.AsyncClient` 连接池、强制超时配置、指数退避重试、主备模型自动降级、以及用户/会话级限流。

### Phase 3：客服闭环、智能飞轮与生产级运维（P2）
5. **人工坐席接管与全周期工单闭环（`change-05-human-handover-and-ticket-closure`）**
   - 建立会话托管状态机（`AI_HOSTED → QUEUING → HUMAN_HOSTED → CLOSED`）：转人工后锁定 AI 静音、自动生成上下文摘要与订单卡片推送坐席、支持坐席结单后交回 AI。
   - 扩展工单模型：补齐 `user_id`、`order_id`、`priority`（SLA）、凭证附件 URL，统一 `ticket_type` 枚举（`售后/退款/投诉/咨询`），新增 `query_ticket_status` 工具供买家自助查询工单进度。
6. **高质量数据飞轮与知识库 CDC 同步（`change-06-knowledge-flywheel-and-cdc`）**
   - 反馈接口增加点踩归因枚举（`知识缺失 / 答非所问 / 政策不满 / 查单异常`），仅知识类归因进入知识缺口池，其余进入体验/路由分析看板。
   - 飞轮查重升级为“向量召回 Top-10 候选 → LLM 精确判重”，移除 200 条硬截断；支持高发已驳回项按周期/阈值自动重开。
   - 知识库 Chunk 增加真实业务 `category` 与 `effective_from / effective_to` 生效期字段，检索自动过滤过期条款。
   - MySQL → Milvus 同步升级为 Outbox 事件表 + 异步 Worker 同步 + 软删除双删 + 定时对账巡检，消除在线频繁 `flush()`。
7. **异步 Worker 隔离与生产级运维基建（`change-07-production-ops-and-worker-isolation`）**
   - 将会话异步摘要（`summarizer`）与离线评估/建库/训练任务迁至独立异步任务队列（ARQ/Celery + Redis 分布式防抖锁），与在线 Web 进程彻底资源隔离。
   - 新增 `/healthz`（存活）与 `/readyz`（检查 MySQL、Milvus、Redis、Checkpointer）探针。
   - 日志升级为 JSON 结构化日志 + 轮转（Rotating/stdout）+ 全链路 `request_id`/`trace_id`。
   - 引入 Alembic 版本化数据库迁移、提供应用生产 Dockerfile 与密钥外置规范，清理仓库残留 `tmp-*` 调试文件。

---

## 5. OpenSpec + SDD 变更规划总览

所有改动均以独立 OpenSpec Change 推进，严格遵循 **`<角色>可以<完成某个目标>，从而<获得某种结果>`** 价值契约：

| 阶段 | Change ID | 核心用户故事（`<角色>可以<完成某个目标>，从而<获得某种结果>`） | 关联问题 |
| :--- | :--- | :--- | :--- |
| **Phase 1** | `change-01-auth-and-data-isolation` | **C端买家与B端运营人员**可以通过统一的身份认证、RBAC 权限校验与资源归属校验机制访问各自被授权的接口与数据，从而杜绝会话越权、退款越权、公网误清库及敏感信息泄露等安全资损风险。 | P0-1, P0-2, P0-5 |
| **Phase 1** | `change-02-deterministic-refund-and-safe-react` | **C端买家**可以在发起退款或触发多步复杂查询时获得基于确定性业务规则的准确资格判定与安全兜底回复，从而避免因模型软判定导致的误放行/误拒以及步数触顶引发的会话永久损坏。 | P0-3, P0-4 |
| **Phase 2** | `change-03-multi-intent-hybrid-routing` | **C端买家**可以在单条消息中同时表达情绪与多项业务/政策诉求并获得连贯的多轮追问响应，从而一次对话即可解决复合问题并大幅降低首字等待延迟（TTFT）。 | P1-4, P1-5, P1-2 |
| **Phase 2** | `change-04-scalable-runtime-and-llm-gateway` | **平台运维工程师**可以在多副本水平扩展与上游模型/MCP 抖动场景下稳定承载高并发客服流量，从而保障会话状态不串扰、检索与工具发现不阻塞且系统具备自动降级自愈能力。 | P1-1, P1-2, P1-3 |
| **Phase 3** | `change-05-human-handover-and-ticket-closure` | **C端买家与人工客服坐席**可以通过完整的 AI/人工会话托管状态机与全字段工单系统完成无缝转接与进度追踪，从而消除人工介入时 AI 插嘴的问题并实现售后工单的自助闭环。 | P2-1 |
| **Phase 3** | `change-06-knowledge-flywheel-and-cdc` | **知识库运营人员**可以通过带反馈归因、向量查重、生效期管理与异步同步的知识飞轮系统维护高质量 FAQ，从而避免无效点踩噪声污染队列并确保知识上下架与向量库强一致。 | P2-2, P2-3 |
| **Phase 3** | `change-07-production-ops-and-worker-isolation` | **平台运维与算法工程师**可以通过独立异步 Worker 队列、容器化部署、健康探针与结构化日志运维线上客服系统，从而防止离线重任务拖垮在线服务并具备可观测、可平滑迁移的生产运维能力。 | P2-4, P2-5 |

---

## 6. 里程碑与发布验收标准

1. **M1（Phase 1 封板）**：通过全量安全回归测试（越权测试返回 403/404、幂等重放不重复建单、触顶 ReAct 续聊不报 400、退款资格规则单测 100% 覆盖）。
2. **M2（Phase 2 封板）**：多实例（≥ 2 副本）压测下无并发状态错乱；复合意图评测集一次答全率 ≥ 90%；P95 TTFT ≤ 2.0s；注入单台 MCP 12s 假死与主模型 502 时系统自动降级且不阻塞。
3. **M3（Phase 3 封板）**：转人工状态机端到端联调通过；飞轮归因过滤与知识下架同步校验通过；K8s/Docker Compose 下 `/healthz`、`/readyz` 与 Alembic 迁移验证通过。
