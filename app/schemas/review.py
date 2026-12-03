# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
from pydantic import BaseModel


class ApproveRequest(BaseModel):
    approved_answer: str
    category: str = "飞轮沉淀"       # v2.0 change-06: 支持运营指定真实业务类目
    effective_from: int = 0         # Unix 秒,0=立即生效
    effective_to: int = 0           # Unix 秒,0=长期有效
