"""JWT RS256 验签与用户上下文。AI 服务只验签，不签发。"""
from dataclasses import dataclass

import jwt
from fastapi import Header

from .errors import AppError
from .settings import settings


@dataclass(frozen=True)
class UserCtx:
    user_id: str
    role: str
    dept_id: str
    dept_scope: tuple[str, ...]
    max_level: int


_public_key: bytes | None = None


def load_public_key() -> bytes:
    global _public_key
    if not settings.jwt_public_key_path:
        raise RuntimeError("未配置 JWT 公钥路径")
    with open(settings.jwt_public_key_path, "rb") as f:
        _public_key = f.read()
    return _public_key


def reset_public_key() -> None:
    """测试用：清空已加载公钥。"""
    global _public_key
    _public_key = None


def decode_token(token: str) -> UserCtx:
    """验签并解析 JWT，返回最小用户上下文。

    必填 claim：exp、sub、role、dept_id、dept_scope、max_level。
    缺任一或签名/签发方/受众不匹配都会抛 PyJWTError，由调用方转 401。
    """
    key = _public_key or load_public_key()
    # 空字符串不参与校验，交由 PyJWT 的 None 语义处理
    issuer = settings.jwt_issuer or None
    audience = settings.jwt_audience or None
    payload = jwt.decode(
        token,
        key,
        algorithms=settings.jwt_algorithms,
        issuer=issuer,
        audience=audience,
        options={"require": ["exp", "sub", "role", "dept_id", "dept_scope", "max_level"]},
    )
    return UserCtx(
        user_id=str(payload["sub"]),
        role=str(payload["role"]),
        dept_id=str(payload["dept_id"]),
        dept_scope=tuple(payload["dept_scope"]),
        max_level=int(payload["max_level"]),
    )


async def get_current_user(authorization: str | None = Header(default=None)) -> UserCtx:
    """FastAPI 依赖：从 Authorization 头取 Bearer Token 并验签。

    失败一律返回 401，不区分「没带」和「带了但无效」，避免泄露判断细节。
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError(401, "ERR_UNAUTHORIZED", "未携带或 Token 无效")
    try:
        return decode_token(authorization.removeprefix("Bearer ").strip())
    except jwt.PyJWTError as exc:
        raise AppError(401, "ERR_UNAUTHORIZED", "未携带或 Token 无效") from exc
