"""v2.0 JSON 结构化日志与全链路 request_id 上下文 (change-07)。"""
import contextvars
import datetime as dt
import json
import logging
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


def get_request_id() -> str:
    return request_id_var.get()


class JsonLogFormatter(logging.Formatter):
    """输出结构化 JSON 日志，自动携带 request_id 与 UTC/本地时间戳。"""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": dt.datetime.now().isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": get_request_id(),
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


class RequestIDMiddleware(BaseHTTPMiddleware):
    """ASGI 中间件：透传或生成 X-Request-ID，并写入 contextvar 与响应头。"""

    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            request_id_var.reset(token)
