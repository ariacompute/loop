"""统一错误码与对外消息。

约束：错误消息必须 actionable，且不得包含令牌、PSK、公钥明文。
"""

from __future__ import annotations

from typing import Any


class LoopError(Exception):
    """带结构化错误码的异常，供 HTTP 层统一转换。"""

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int = 400,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.detail = detail or {}

    def to_payload(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "detail": self.detail}

    def __str__(self) -> str:  # pragma: no cover - 便于日志
        return f"[{self.code}] {self.message}"


# ---- 错误码常量（与审计 reason_code 对齐）----
NO_PEER = "NO_PEER"
PEER_NOT_ALLOWED = "PEER_NOT_ALLOWED"
NO_TOKEN = "NO_TOKEN"
BAD_SIGNATURE = "BAD_SIGNATURE"
TOKEN_EXPIRED = "TOKEN_EXPIRED"
WRONG_ISSUER = "WRONG_ISSUER"
WRONG_AUDIENCE = "WRONG_AUDIENCE"
SCOPE_DENIED = "SCOPE_DENIED"
TOKEN_REVOKED = "TOKEN_REVOKED"
CAPABILITY_DENIED = "CAPABILITY_DENIED"
SCHEMA_INVALID = "SCHEMA_INVALID"
UNKNOWN_COMPONENT = "UNKNOWN_COMPONENT"
CONFIG_INVALID = "CONFIG_INVALID"
TAILCAT_MISSING = "TAILCAT_MISSING"
TAILCAT_VERSION_MISMATCH = "TAILCAT_VERSION_MISMATCH"
SESSION_MISSING = "SESSION_MISSING"
