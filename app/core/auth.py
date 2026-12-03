"""v2.0 统一身份认证与 RBAC 鉴权模块 (change-01)。

零外部加密库依赖，基于标准库 HMAC-SHA256 实现标准 JWT 签发与验签：
- 生产模式 (settings.env == "production") 下强制开启鉴权，忽略 auth_enabled 开关。
- 开发/测试模式若关闭 auth_enabled，仍支持显式携带 Authorization 时严格验签；
  未携带时回落开发默认身份，便于兼容历史单测与本地调试。
"""
import base64
import hashlib
import hmac
import json
import time
from typing import Literal

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel

from app.config import settings

RoleType = Literal["customer", "csr", "kb_operator", "admin"]


class AuthUser(BaseModel):
    user_id: str
    role: RoleType = "customer"
    is_dev_fallback: bool = False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + pad)


def create_access_token(
    user_id: str,
    role: RoleType = "customer",
    ttl_seconds: int | None = None,
    secret: str | None = None,
) -> str:
    """签发 HS256 JWT。"""
    now = int(time.time())
    exp = now + (settings.auth_jwt_ttl_seconds if ttl_seconds is None else ttl_seconds)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": user_id, "role": role, "iat": now, "exp": exp}
    h_seg = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_seg = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    key = (secret if secret is not None else settings.auth_jwt_secret).encode("utf-8")
    sig = hmac.new(key, signing_input, hashlib.sha256).digest()
    return f"{h_seg}.{p_seg}.{_b64url_encode(sig)}"


def decode_access_token(token: str, secret: str | None = None) -> AuthUser:
    """验签并解析 JWT，失败统一抛 HTTP 401。"""
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="无效的认证令牌")
    h_seg, p_seg, s_seg = parts
    try:
        header = json.loads(_b64url_decode(h_seg))
        if header.get("alg") != "HS256":
            raise HTTPException(status_code=401, detail="不支持的令牌算法")
        signing_input = f"{h_seg}.{p_seg}".encode("ascii")
        key = (secret if secret is not None else settings.auth_jwt_secret).encode("utf-8")
        expected = hmac.new(key, signing_input, hashlib.sha256).digest()
        actual = _b64url_decode(s_seg)
        if not hmac.compare_digest(expected, actual):
            raise HTTPException(status_code=401, detail="认证令牌签名无效")
        payload = json.loads(_b64url_decode(p_seg))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail="认证令牌解析失败") from exc

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp < time.time():
        raise HTTPException(status_code=401, detail="认证令牌已过期")
    sub = payload.get("sub")
    role = payload.get("role", "customer")
    if not isinstance(sub, str) or not sub.strip():
        raise HTTPException(status_code=401, detail="认证令牌缺少主体标识")
    if role not in ("customer", "csr", "kb_operator", "admin"):
        raise HTTPException(status_code=401, detail="认证令牌角色非法")
    return AuthUser(user_id=sub, role=role)


def is_auth_enforced() -> bool:
    """生产环境强制启用认证；非生产环境按 settings.auth_enabled 控制。"""
    return settings.env == "production" or settings.auth_enabled


async def get_current_user(
    authorization: str | None = Header(default=None),
) -> AuthUser:
    """FastAPI 认证依赖：提取并验证 Bearer JWT。"""
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise HTTPException(status_code=401, detail="Authorization 格式应为 Bearer <token>")
        return decode_access_token(token.strip())

    if not is_auth_enforced():
        return AuthUser(user_id="dev-user", role="admin", is_dev_fallback=True)
    raise HTTPException(status_code=401, detail="缺少认证凭证")


def require_roles(*allowed_roles: RoleType):
    """FastAPI RBAC 依赖工厂：校验当前用户角色是否在允许列表内。"""
    allowed = set(allowed_roles)

    async def _checker(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if user.role not in allowed:
            raise HTTPException(status_code=403, detail="无权限访问该资源")
        return user

    return _checker


def resolve_user_id(user: AuthUser, fallback_user_id: str | None = None) -> str:
    """生产/鉴权模式下始终以 Token 主体为准；仅开发关闭鉴权时允许兼容请求体 user_id。"""
    if user.is_dev_fallback and fallback_user_id:
        return fallback_user_id
    return user.user_id
