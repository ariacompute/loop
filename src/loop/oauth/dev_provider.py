"""离线开发用令牌签发器（LOOP_AUTH_MODE=dev）。

用途：在没有 Keycloak 的环境中仍能跑通完整的「签发 → 验签 → scope → 撤销」链路。
注意：这是显式标注的开发模式，使用进程内随机 HS256 密钥，重启即失效。
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from typing import Any

import jwt


@dataclass
class DevAuthProvider:
    issuer: str
    audience: str
    subject: str = "alice"
    secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    kid: str = "loop-dev-key"
    ttl: int = 300

    def keys(self) -> dict[str, Any]:
        return {self.kid: self.secret}

    def issue(
        self,
        *,
        scopes: tuple[str, ...] = ("mcp:read",),
        ttl: int | None = None,
        jti: str | None = None,
    ) -> dict[str, Any]:
        now = int(time.time())
        token_ttl = ttl if ttl is not None else self.ttl
        claims = {
            "iss": self.issuer,
            "aud": self.audience,
            "azp": self.audience,
            "sub": self.subject,
            "iat": now,
            "nbf": now,
            "exp": now + token_ttl,
            "scope": " ".join(scopes),
            "jti": jti or secrets.token_hex(8),
        }
        token = jwt.encode(
            claims, self.secret, algorithm="HS256", headers={"kid": self.kid, "typ": "JWT"}
        )
        return {
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": token_ttl,
            "scope": " ".join(scopes),
            "jti": claims["jti"],
            "payload": claims,
        }
