"""OAuth 2.0 client: authorization redirect, code exchange, refresh and revocation.

Public client + PKCE, so no client_secret is held.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Iterable
from urllib.parse import urlencode

import httpx

from ..config import Settings
from ..errors import (
    AUTH_BAD_RESPONSE,
    AUTH_REJECTED,
    AUTH_UPSTREAM_ERROR,
    INVALID_TOKEN_RESPONSE,
    LoopError,
)


@dataclass
class TokenSet:
    access_token: str
    token_type: str = "Bearer"
    expires_in: int = 0
    refresh_token: str | None = None
    scope: str = ""
    id_token: str | None = None
    obtained_at: float = field(default_factory=time.time)

    @property
    def expires_at(self) -> float:
        return self.obtained_at + max(self.expires_in, 0)

    def is_expired(self, skew: int = 10) -> bool:
        if self.expires_in <= 0:
            return False
        return time.time() >= (self.expires_at - skew)

    @classmethod
    def from_response(cls, payload: dict[str, Any]) -> "TokenSet":
        if "access_token" not in payload:
            raise LoopError(INVALID_TOKEN_RESPONSE, "Auth service response missing access_token", 502)
        return cls(
            access_token=str(payload["access_token"]),
            token_type=str(payload.get("token_type", "Bearer")),
            expires_in=int(payload.get("expires_in", 0) or 0),
            refresh_token=payload.get("refresh_token"),
            scope=str(payload.get("scope", "")),
            id_token=payload.get("id_token"),
        )


class OAuthClient:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._http = http_client

    def _client(self) -> tuple[httpx.AsyncClient, bool]:
        if self._http is not None:
            return self._http, False
        return httpx.AsyncClient(timeout=10.0), True

    def build_authorize_url(
        self,
        *,
        state: str,
        code_challenge: str,
        scopes: Iterable[str] | None = None,
        nonce: str | None = None,
    ) -> str:
        params = {
            "response_type": "code",
            "client_id": self.settings.oauth_client_id,
            "redirect_uri": self.settings.redirect_uri,
            "scope": " ".join(scopes or self.settings.oauth_scopes),
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        if nonce:
            params["nonce"] = nonce
        return f"{self.settings.authorization_endpoint}?{urlencode(params)}"

    async def exchange_code(self, *, code: str, code_verifier: str) -> TokenSet:
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.settings.redirect_uri,
            "client_id": self.settings.oauth_client_id,
            "code_verifier": code_verifier,
        }
        payload = await self._post_form(self.settings.token_endpoint, data, "code exchange")
        return TokenSet.from_response(payload)

    async def refresh(self, *, refresh_token: str) -> TokenSet:
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.settings.oauth_client_id,
        }
        payload = await self._post_form(self.settings.token_endpoint, data, "token refresh")
        return TokenSet.from_response(payload)

    async def revoke(self, *, token: str, hint: str = "access_token") -> bool:
        data = {
            "token": token,
            "token_type_hint": hint,
            "client_id": self.settings.oauth_client_id,
        }
        client, owns = self._client()
        try:
            response = await client.post(
                self.settings.revoke_endpoint,
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        finally:
            if owns:
                await client.aclose()
        # RFC 7009: both success and already-revoked return 200
        return response.status_code < 400

    async def _post_form(self, url: str, data: dict[str, str], action: str) -> dict[str, Any]:
        client, owns = self._client()
        try:
            response = await client.post(
                url,
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        except httpx.HTTPError as exc:  # pragma: no cover - network error
            raise LoopError(AUTH_UPSTREAM_ERROR, f"{action} failed: auth service unreachable", 503) from exc
        finally:
            if owns:
                await client.aclose()

        if response.status_code >= 400:
            reason = ""
            try:
                reason = str(response.json().get("error", ""))
            except Exception:
                reason = response.text[:80]
            raise LoopError(AUTH_REJECTED, f"{action} rejected: {reason or response.status_code}", 401)

        try:
            return response.json()
        except ValueError as exc:
            raise LoopError(AUTH_BAD_RESPONSE, f"{action} response is not JSON", 502) from exc

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()
