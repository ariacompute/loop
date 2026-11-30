"""Local token verification: JWKS cache + signature/iss/aud/exp/scope/revocation checks.

Design notes:
- Local verification, no introspection, to avoid hitting the auth service on every request.
- JWKS is cached by TTL; on a kid miss we force one refresh (supports key rotation).
- Revocation is supplemented by a local jti registry (a revoked Keycloak token may still be
  valid within its lifetime).
"""

from __future__ import annotations

import inspect
import threading
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping

import httpx
import jwt
from jwt import PyJWK

from ..errors import (
    BAD_SIGNATURE,
    NO_TOKEN,
    NONCE_MISMATCH,
    SCOPE_DENIED,
    TOKEN_EXPIRED,
    TOKEN_REVOKED,
    WRONG_AUDIENCE,
    WRONG_ISSUER,
    LoopError,
    safe_exception_detail,
)

ALLOWED_ALGORITHMS = frozenset({"RS256", "RS384", "RS512", "ES256", "ES384", "HS256"})

KeysLoader = Callable[[], Mapping[str, Any] | Awaitable[Mapping[str, Any]]]


@dataclass(frozen=True)
class TokenClaims:
    subject: str
    scopes: tuple[str, ...]
    raw: Mapping[str, Any]

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes


class RevocationRegistry:
    """In-process jti revocation registry (PoC-grade; production should use shared storage)."""

    def __init__(self) -> None:
        self._revoked: set[str] = set()
        self._lock = threading.Lock()

    def revoke(self, jti: str | None) -> None:
        if not jti:
            return
        with self._lock:
            self._revoked.add(jti)

    def is_revoked(self, jti: str | None) -> bool:
        if not jti:
            return False
        with self._lock:
            return jti in self._revoked


class TokenVerifier:
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        jwks_uri: str | None = None,
        keys_loader: KeysLoader | None = None,
        ttl: float = 300.0,
        revoked: RevocationRegistry | None = None,
        leeway: int = 0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.issuer = issuer
        self.audience = audience
        self.jwks_uri = jwks_uri
        self._keys_loader = keys_loader
        self._ttl = ttl
        self._revoked = revoked or RevocationRegistry()
        self._leeway = leeway
        self._http = http_client
        self._keys: dict[str, Any] = {}
        self._fetched_at = 0.0
        self._lock = threading.Lock()

    # ---- public key loading ----
    async def _get_keys(self, force: bool = False) -> dict[str, Any]:
        with self._lock:
            fresh = (time.time() - self._fetched_at) < self._ttl
            if self._keys and fresh and not force:
                return dict(self._keys)

        keys = await self._load_keys()
        with self._lock:
            self._keys = keys
            self._fetched_at = time.time()
        return dict(keys)

    async def _load_keys(self) -> dict[str, Any]:
        if self._keys_loader is not None:
            result = self._keys_loader()
            if inspect.isawaitable(result):
                result = await result
            return _normalise_keys(result)

        if not self.jwks_uri:
            raise LoopError(BAD_SIGNATURE, "No JWKS source configured; cannot verify signature", 500)

        owns_client = self._http is None
        client = self._http or httpx.AsyncClient(timeout=5.0)
        try:
            response = await client.get(self.jwks_uri)
            response.raise_for_status()
            payload = response.json()
        except LoopError:
            raise
        except Exception as exc:  # pragma: no cover - network error
            raise LoopError(
                BAD_SIGNATURE,
                f"Failed to fetch JWKS: {safe_exception_detail(exc, 'network error')}",
                503,
            ) from exc
        finally:
            if owns_client:
                await client.aclose()

        raw_keys = payload.get("keys") if isinstance(payload, dict) else None
        if not raw_keys:
            raise LoopError(BAD_SIGNATURE, "JWKS contains no public keys", 503)
        return _normalise_keys({jwk.get("kid", ""): jwk for jwk in raw_keys})

    @staticmethod
    def _select_key(keys: Mapping[str, Any], kid: str | None) -> Any | None:
        if kid and kid in keys:
            return keys[kid]
        if kid is None and len(keys) == 1:
            return next(iter(keys.values()))
        return None

    # ---- verification ----
    async def verify(self, token: str | None, required_scope: str | None = None) -> TokenClaims:
        if not token:
            raise LoopError(NO_TOKEN, "Missing access token", 401)

        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as exc:
            raise LoopError(BAD_SIGNATURE, "Token header is not parseable", 401) from exc

        alg = header.get("alg")
        kid = header.get("kid")
        if alg not in ALLOWED_ALGORITHMS:
            raise LoopError(BAD_SIGNATURE, f"Unsupported signing algorithm: {alg}", 401)

        keys = await self._get_keys()
        key = self._select_key(keys, kid)
        if key is None:
            keys = await self._get_keys(force=True)
            key = self._select_key(keys, kid)
        if key is None:
            raise LoopError(BAD_SIGNATURE, "No signing public key matches the kid", 401)

        try:
            payload = jwt.decode(
                token,
                key,
                algorithms=[alg],
                issuer=self.issuer,
                leeway=self._leeway,
                options={"verify_aud": False, "require": ["exp", "iat", "iss"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise LoopError(TOKEN_EXPIRED, "Access token has expired", 401) from exc
        except jwt.InvalidIssuerError as exc:
            raise LoopError(WRONG_ISSUER, "Access token issuer does not match", 401) from exc
        except jwt.InvalidSignatureError as exc:
            raise LoopError(BAD_SIGNATURE, "Access token signature is invalid", 401) from exc
        except jwt.InvalidTokenError as exc:
            raise LoopError(
                BAD_SIGNATURE,
                f"Access token verification failed: {safe_exception_detail(exc, 'invalid token')}",
                401,
            ) from exc

        self._check_audience(payload)
        scopes = _extract_scopes(payload)

        if required_scope and required_scope not in scopes:
            raise LoopError(SCOPE_DENIED, f"Missing required scope: {required_scope}", 403)

        jti = payload.get("jti")
        if self._revoked.is_revoked(jti):
            raise LoopError(TOKEN_REVOKED, "Access token has been revoked", 401)

        return TokenClaims(subject=str(payload.get("sub", "")), scopes=scopes, raw=payload)

    async def verify_id_token(
        self, id_token: str | None, expected_nonce: str | None
    ) -> Mapping[str, Any]:
        """Bind the OIDC authentication result to the locally staged nonce."""
        if not id_token or not expected_nonce:
            raise LoopError(NONCE_MISMATCH, "OIDC ID token or nonce is missing", 401)

        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.InvalidTokenError as exc:
            raise LoopError(BAD_SIGNATURE, "ID token header is not parseable", 401) from exc
        alg = header.get("alg")
        kid = header.get("kid")
        if alg not in ALLOWED_ALGORITHMS:
            raise LoopError(BAD_SIGNATURE, f"Unsupported signing algorithm: {alg}", 401)

        keys = await self._get_keys()
        key = self._select_key(keys, kid)
        if key is None:
            keys = await self._get_keys(force=True)
            key = self._select_key(keys, kid)
        if key is None:
            raise LoopError(BAD_SIGNATURE, "No signing public key matches the ID token kid", 401)

        try:
            payload = jwt.decode(
                id_token,
                key,
                algorithms=[alg],
                issuer=self.issuer,
                leeway=self._leeway,
                options={"verify_aud": False, "require": ["exp", "iat", "iss", "nonce"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise LoopError(TOKEN_EXPIRED, "ID token has expired", 401) from exc
        except jwt.InvalidIssuerError as exc:
            raise LoopError(WRONG_ISSUER, "ID token issuer does not match", 401) from exc
        except jwt.InvalidSignatureError as exc:
            raise LoopError(BAD_SIGNATURE, "ID token signature is invalid", 401) from exc
        except jwt.InvalidTokenError as exc:
            raise LoopError(
                BAD_SIGNATURE,
                f"ID token verification failed: {safe_exception_detail(exc, 'invalid token')}",
                401,
            ) from exc

        self._check_audience(payload)
        if payload.get("nonce") != expected_nonce:
            raise LoopError(NONCE_MISMATCH, "ID token nonce does not match the authorization request", 401)
        return payload

    def _check_audience(self, payload: Mapping[str, Any]) -> None:
        aud = payload.get("aud")
        aud_list = [aud] if isinstance(aud, str) else list(aud or [])
        # `azp` may narrow `aud`; it must never replace it. Both claims have to
        # name this client when present.
        if self.audience not in aud_list:
            raise LoopError(WRONG_AUDIENCE, "Token audience does not match the current client", 403)
        azp = payload.get("azp")
        if azp is not None and azp != self.audience:
            raise LoopError(WRONG_AUDIENCE, "Token authorized party does not match the current client", 403)

    def revoke(self, jti: str | None) -> None:
        self._revoked.revoke(jti)


def _extract_scopes(payload: Mapping[str, Any]) -> tuple[str, ...]:
    scope_raw = payload.get("scope", "")
    if isinstance(scope_raw, str):
        scopes = tuple(scope_raw.split())
    else:
        scopes = tuple(scope_raw or ())
    if not scopes:
        scp = payload.get("scp")
        if isinstance(scp, list):
            scopes = tuple(str(item) for item in scp)
    return scopes


def _normalise_keys(raw: Mapping[str, Any]) -> dict[str, Any]:
    keys: dict[str, Any] = {}
    for kid, value in raw.items():
        if isinstance(value, Mapping):
            try:
                keys[kid] = PyJWK(dict(value)).key
            except Exception:  # pragma: no cover - invalid JWK
                continue
        else:
            keys[kid] = value
    return keys
