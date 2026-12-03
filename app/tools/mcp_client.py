# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
"""ch08 MCP Client:MultiServerMCPClient 多 Server 接入,现问现拿(每次现拉工具清单,
adapters 每次调用新建 session——Server 侧加工具,客服系统不重启即可见)。
权限/格式化只认我们侧:Server 自报的用途描述仅供模型参考,能不能调按 registry.WRITE_TOOLS。"""
import asyncio
import logging
import time
from dataclasses import dataclass, field

from langchain_mcp_adapters.client import MultiServerMCPClient

from app.config import settings
from app.tools import registry
from app.tools.registry import ToolSpec

logger = logging.getLogger(__name__)


def _translate(mapping: dict[str, str], code):
    return mapping.get(code, code)


def _fmt_logistics(d: dict) -> dict:
    return {"tracking_no": d.get("tracking_no"),
            "status": _translate({"PICKED_UP": "已揽件", "IN_TRANSIT": "运输中",
                                  "DELIVERING": "派送中", "DELIVERED": "已签收"}, d.get("status_code")),
            "current_city": d.get("current_city"), "trace": d.get("trace")}


def _fmt_warranty(d: dict) -> dict:
    return {"order_id": d.get("order_id"),
            "warranty": _translate({"IN_WARRANTY": "在保", "EXPIRED": "已过保"}, d.get("warranty_code")),
            "warranty_until": d.get("warranty_until")}


def _fmt_return(d: dict) -> dict:
    return {"order_id": d.get("order_id"),
            "return_status": _translate({"AUDITING": "审核中", "RETURNING": "退货中",
                                         "REFUNDED": "已退款", "NONE": "无退货记录"}, d.get("return_code")),
            "updated_at": d.get("updated_at")}


# 结果格式化我们侧登记(挑回答用得上的字段 + 内部枚举码翻人话);未登记的 MCP 工具透传
FORMATTERS = {"query_logistics": _fmt_logistics, "query_warranty": _fmt_warranty,
              "query_return_status": _fmt_return}

_client: MultiServerMCPClient | None = None


def _connections() -> dict:
    return {
        "logistics": {"transport": "streamable_http", "url": settings.mcp_logistics_url},
        "aftersales": {"transport": "streamable_http", "url": settings.mcp_aftersales_url},
    }


def get_client() -> MultiServerMCPClient:
    global _client
    if _client is None:
        # handle_tool_errors=False:工具错误抛 ToolException,由执行引擎统一分诊/回灌
        _client = MultiServerMCPClient(_connections(), handle_tool_errors=False)
    return _client


async def _get_tools_of(*, server_name: str):
    """薄壳:单测 monkeypatch 锚点。"""
    return await get_client().get_tools(server_name=server_name)


@dataclass
class _ServerCache:
    specs: list[ToolSpec] = field(default_factory=list)
    updated_at: float = 0.0
    failures: int = 0
    circuit_open_until: float = 0.0


_cache: dict[str, _ServerCache] = {}


def reset_cache() -> None:
    """清空 MCP 清单缓存与熔断状态(单测/运维强制刷新用)。"""
    _cache.clear()


async def _fetch_one_server(server: str, *, force_refresh: bool = False) -> list[ToolSpec]:
    now = time.monotonic()
    st = _cache.setdefault(server, _ServerCache())

    # 1. 熔断开启期间直接跳过,热路径零等待
    if not force_refresh and st.circuit_open_until > now:
        return list(st.specs)

    # 2. 命中有效 TTL 缓存直接返回
    ttl = settings.mcp_cache_ttl_seconds
    if not force_refresh and ttl > 0 and st.updated_at > 0 and (now - st.updated_at) < ttl:
        return list(st.specs)

    try:
        tools = await asyncio.wait_for(_get_tools_of(server_name=server),
                                       timeout=settings.mcp_tool_timeout)
    except Exception as e:  # noqa: BLE001 单台不可达/假死:告警+累计熔断,不拖垮本轮对话
        st.failures += 1
        if st.failures >= settings.mcp_circuit_breaker_threshold:
            st.circuit_open_until = now + settings.mcp_circuit_breaker_cooldown
            logger.warning("MCP Server「%s」连续失败 %s 次,熔断 %.0fs:%s",
                           server, st.failures, settings.mcp_circuit_breaker_cooldown, type(e).__name__)
        else:
            logger.warning("MCP Server「%s」不可达,本轮跳过其工具:%s", server, type(e).__name__)
        return list(st.specs)

    built = [
        registry.spec_from_langchain_tool(
            t, source="mcp", mcp_server=server, format_result=FORMATTERS.get(t.name))
        for t in tools
    ]
    st.specs = built
    st.updated_at = now
    st.failures = 0
    st.circuit_open_until = 0.0
    return list(built)


async def fetch_mcp_specs(*, force_refresh: bool = False) -> list[ToolSpec]:
    """并发拉取多台 MCP Server 工具清单(v2.0 change-04: TTL 缓存 + 熔断保护)。"""
    servers = list(_connections())
    results = await asyncio.gather(
        *(_fetch_one_server(s, force_refresh=force_refresh) for s in servers)
    )
    specs: list[ToolSpec] = []
    for part in results:
        specs.extend(part)
    return specs
