"""Offline dev token issuer (LOOP_AUTH_MODE=dev).

Purpose: still run the full "issue -> verify -> scope -> revoke" chain without Keycloak.
Note: this is an explicitly labeled dev mode using an in-process random HS256 key that is lost on restart.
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
        subject: str | None = None,
    ) -> dict[str, Any]:
        """Issue a dev token; callers may supply a per-session subject."""
        now = int(time.time())
        token_ttl = ttl if ttl is not None else self.ttl
        claims = {
            "iss": self.issuer,
            "aud": self.audience,
            "azp": self.audience,
            "sub": subject or self.subject,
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
