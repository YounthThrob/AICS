# MewHelp OpenSpec Project Context

## Purpose
MewHelp 是一个面向电商场景的生产级智能客服 Agent 系统（v2.0 演进目标），覆盖多轮对话、商品/订单/物流/售后查询、确定性退款资格校验与人工确认、知识库混合检索、人工坐席接管、数据飞轮与在线可观测性。

## Tech Stack
- **Web / API**：Python 3.12+, FastAPI, Uvicorn, Pydantic v2, SSE Streaming
- **Agent 编排**：LangGraph, LangChain, MCP (`langchain-mcp-adapters`, `FastMCP`)
- **数据存储**：MySQL 8 (SQLAlchemy Async + Alembic), Milvus Standalone (Dense + BM25 Sparse), Redis (分布式锁 / 限流 / 任务队列 / 缓存), PostgreSQL/Redis (生产 Checkpointer)
- **模型与推理**：OpenAI 兼容 Chat/Embedding 上游, Jina/Cohere 兼容 Rerank 上游, 本地 ONNX Runtime (ch10 主题分类器)
- **可观测与测试**：Langfuse v4, JSON 结构化日志, `pytest` + `pytest-asyncio`

## Architecture Conventions (SDD Constraints)
1. **Spec First**：任何功能改动必须先在 `openspec/changes/<change-id>/` 下定义 `proposal.md`、`design.md`、`tasks.md` 和 `specs/<capability>/spec.md`，确认场景（Scenario）后再实现代码。
2. **Value Contract**：每个 Change 的 `proposal.md` 必须明确给出至少一条符合 **`<角色>可以<完成某个目标>，从而<获得某种结果>`** 格式的核心价值陈述。
3. **Rule vs. LLM Boundary**：涉及资金、权限、状态机与幂等的强确定性逻辑必须由后端代码/规则引擎裁决，禁止交由 LLM 软判定。
4. **Never-Crash Runtime**：工具执行、观测回调、MCP 探测、后台摘要均遵循降级契约，非核心依赖故障不得拖垮在线对话主链路。
5. **Security by Default**：所有用户身份只能从认证上下文解析，禁止信任客户端请求体中的 `user_id`；所有外部参数进入存储/检索前必须校验或转义。

## Directory Structure
- `openspec/project.md`：本文件，全局架构与规范约束
- `openspec/changes/<change-id>/`：各独立演进变更包
  - `proposal.md`：业务价值、变更范围与影响面
  - `design.md`：架构决策、接口契约、数据模型与降级策略
  - `tasks.md`：分步可验证的实施与测试清单
  - `specs/<capability>/spec.md`：按 `ADDED/MODIFIED/REMOVED Requirements` 编写的可测规格与 Given/When/Then 场景
