"""令牌本地校验：JWKS 缓存 + 签名/iss/aud/exp/scope/撤销判定。

设计要点：
- 本地验签，不走 introspection，避免每个请求打授权服务。
- JWKS 按 TTL 缓存，kid 未命中时强制刷新一次（支持轮换）。
- 撤销通过本地 jti 注册表补充（Keycloak 撤销后 access token 仍可能在有效期内）。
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
    SCOPE_DENIED,
    TOKEN_EXPIRED,
    TOKEN_REVOKED,
    WRONG_AUDIENCE,
    WRONG_ISSUER,
    LoopError,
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
    """进程内 jti 撤销表（PoC 级；生产应落共享存储）。"""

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
        leeway: int = 30,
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

    # ---- 公钥加载 ----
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
            raise LoopError(BAD_SIGNATURE, "未配置 JWKS 来源，无法验签", 500)

        owns_client = self._http is None
        client = self._http or httpx.AsyncClient(timeout=5.0)
        try:
            response = await client.get(self.jwks_uri)
            response.raise_for_status()
            payload = response.json()
        except LoopError:
            raise
        except Exception as exc:  # pragma: no cover - 网络异常
            raise LoopError(BAD_SIGNATURE, f"拉取 JWKS 失败：{exc.__class__.__name__}", 503) from exc
        finally:
            if owns_client:
                await client.aclose()

        raw_keys = payload.get("keys") if isinstance(payload, dict) else None
        if not raw_keys:
            raise LoopError(BAD_SIGNATURE, "JWKS 中没有任何公钥", 503)
        return _normalise_keys({jwk.get("kid", ""): jwk for jwk in raw_keys})

    @staticmethod
    def _select_key(keys: Mapping[str, Any], kid: str | None) -> Any | None:
        if kid and kid in keys:
            return keys[kid]
        if kid is None and len(keys) == 1:
            return next(iter(keys.values()))
        return None

    # ---- 校验 ----
    async def verify(self, token: str | None, required_scope: str | None = None) -> TokenClaims:
        if not token:
            raise LoopError(NO_TOKEN, "缺少访问令牌", 401)

        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as exc:
            raise LoopError(BAD_SIGNATURE, "令牌头部不可解析", 401) from exc

        alg = header.get("alg")
        kid = header.get("kid")
        if alg not in ALLOWED_ALGORITHMS:
            raise LoopError(BAD_SIGNATURE, f"不接受的签名算法：{alg}", 401)

        keys = await self._get_keys()
        key = self._select_key(keys, kid)
        if key is None:
            keys = await self._get_keys(force=True)
            key = self._select_key(keys, kid)
        if key is None:
            raise LoopError(BAD_SIGNATURE, "找不到匹配 kid 的签名公钥", 401)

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
            raise LoopError(TOKEN_EXPIRED, "访问令牌已过期", 401) from exc
        except jwt.InvalidIssuerError as exc:
            raise LoopError(WRONG_ISSUER, "访问令牌签发方不匹配", 401) from exc
        except jwt.InvalidSignatureError as exc:
            raise LoopError(BAD_SIGNATURE, "访问令牌签名无效", 401) from exc
        except jwt.InvalidTokenError as exc:
            raise LoopError(BAD_SIGNATURE, f"访问令牌校验失败：{exc.__class__.__name__}", 401) from exc

        self._check_audience(payload)
        scopes = _extract_scopes(payload)

        if required_scope and required_scope not in scopes:
            raise LoopError(SCOPE_DENIED, f"缺少所需权限范围：{required_scope}", 403)

        jti = payload.get("jti")
        if self._revoked.is_revoked(jti):
            raise LoopError(TOKEN_REVOKED, "访问令牌已被撤销", 401)

        return TokenClaims(subject=str(payload.get("sub", "")), scopes=scopes, raw=payload)

    def _check_audience(self, payload: Mapping[str, Any]) -> None:
        azp = payload.get("azp")
        aud = payload.get("aud")
        aud_list = [aud] if isinstance(aud, str) else list(aud or [])
        if azp != self.audience and self.audience not in aud_list:
            raise LoopError(WRONG_AUDIENCE, "令牌受众与当前客户端不匹配", 403)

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
            except Exception:  # pragma: no cover - 非法 JWK
                continue
        else:
            keys[kid] = value
    return keys
