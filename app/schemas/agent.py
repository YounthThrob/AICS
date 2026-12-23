# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
from pydantic import BaseModel, Field


class AgentRequest(BaseModel):
    user_id: str = Field(min_length=1, description="用户标识")
    message: str = Field(min_length=1, description="用户本轮消息")
    conversation_id: int | None = Field(default=None, description="续接会话,首轮留空")


class ToolCallView(BaseModel):
    id: str
    name: str
    args: dict


class ToolResultView(BaseModel):
    tool_call_id: str
    name: str
    ok: bool
    content: str


class AgentResponse(BaseModel):
    conversation_id: int
    answer: str
    tool_calls: list[ToolCallView]
    tool_results: list[ToolResultView]
    turn_tool_calls: list[ToolCallView] = Field(default_factory=list, description="本轮增量工具调用轨迹")
    turn_tool_results: list[ToolResultView] = Field(default_factory=list, description="本轮增量工具结果轨迹")
    suggested_actions: list = Field(default_factory=list)
    interrupt: dict | None = Field(
        default=None,
        description="中断负载(含 type:select_order 带 orders / confirm_ticket 带 preview);无则 None")
    intent: str = Field(default="", description="本轮主意图")
    intents: list[str] = Field(default_factory=list, description="本轮多标签意图列表")
    route: str = Field(default="", description="本轮图路由结果")
    tokens_used: int = Field(default=0, description="本轮消耗 Token 数")
    trace: dict = Field(default_factory=dict, description="本轮图节点执行留痕")
