"""Token verification: signature, claims, scope, expiry and revocation."""

from __future__ import annotations

import time

import jwt
import pytest

from loop.errors import LoopError
from loop.oauth.verifier import TokenVerifier


async def _expect_code(awaitable, code: str) -> LoopError:
    with pytest.raises(LoopError) as captured:
        await awaitable
    assert captured.value.code == code
    return captured.value


async def test_valid_token(runtime) -> None:
    assert runtime.dev_provider is not None
    issued = runtime.dev_provider.issue(scopes=("mcp:read",))
    claims = await runtime.verifier.verify(issued["access_token"], "mcp:read")
    assert claims.subject == "alice"
    assert "mcp:read" in claims.scopes
    assert claims.raw["jti"] == issued["jti"]


async def test_missing_token(runtime) -> None:
    await _expect_code(runtime.verifier.verify(None, "mcp:read"), "NO_TOKEN")


async def test_scope_denied(runtime) -> None:
    assert runtime.dev_provider is not None
    issued = runtime.dev_provider.issue(scopes=("mcp:read",))
    await _expect_code(runtime.verifier.verify(issued["access_token"], "mcp:write"), "SCOPE_DENIED")


async def test_expired_token(runtime) -> None:
    assert runtime.dev_provider is not None
    issued = runtime.dev_provider.issue(scopes=("mcp:read",), ttl=-120)
    await _expect_code(runtime.verifier.verify(issued["access_token"], "mcp:read"), "TOKEN_EXPIRED")


async def test_revoked_token(runtime) -> None:
    assert runtime.dev_provider is not None
    issued = runtime.dev_provider.issue(scopes=("mcp:read",))
    claims = await runtime.verifier.verify(issued["access_token"], "mcp:read")
    runtime.verifier.revoke(claims.raw.get("jti"))
    await _expect_code(runtime.verifier.verify(issued["access_token"], "mcp:read"), "TOKEN_REVOKED")


async def test_wrong_issuer(runtime) -> None:
    assert runtime.dev_provider is not None
    dev = runtime.dev_provider
    now = int(time.time())
    token = jwt.encode(
        {
            "iss": "http://evil/realms/loop",
            "aud": dev.audience,
            "azp": dev.audience,
            "sub": "alice",
            "iat": now,
            "exp": now + 300,
            "scope": "mcp:read",
            "jti": "evil",
        },
        dev.secret,
        algorithm="HS256",
        headers={"kid": dev.kid},
    )
    await _expect_code(runtime.verifier.verify(token, "mcp:read"), "WRONG_ISSUER")


async def test_wrong_audience(runtime) -> None:
    assert runtime.dev_provider is not None
    dev = runtime.dev_provider
    now = int(time.time())
    token = jwt.encode(
        {
            "iss": dev.issuer,
            "aud": "another-client",
            "azp": "another-client",
            "sub": "alice",
            "iat": now,
            "exp": now + 300,
            "scope": "mcp:read",
            "jti": "other",
        },
        dev.secret,
        algorithm="HS256",
        headers={"kid": dev.kid},
    )
    await _expect_code(runtime.verifier.verify(token, "mcp:read"), "WRONG_AUDIENCE")


async def test_bad_signature(runtime) -> None:
    assert runtime.dev_provider is not None
    dev = runtime.dev_provider
    now = int(time.time())
    token = jwt.encode(
        {
            "iss": dev.issuer,
            "aud": dev.audience,
            "azp": dev.audience,
            "sub": "alice",
            "iat": now,
            "exp": now + 300,
            "scope": "mcp:read",
            "jti": "forged",
        },
        "not-the-real-secret",
        algorithm="HS256",
        headers={"kid": dev.kid},
    )
    await _expect_code(runtime.verifier.verify(token, "mcp:read"), "BAD_SIGNATURE")


async def test_kid_rotation_refetches_keys() -> None:
    state = {"keys": {"k1": "secret-one"}}
    verifier = TokenVerifier(
        issuer="http://iss", audience="aud", keys_loader=lambda: state["keys"], ttl=3600
    )
    now = int(time.time())
    claims = {
        "iss": "http://iss",
        "aud": "aud",
        "azp": "aud",
        "sub": "alice",
        "iat": now,
        "exp": now + 300,
        "scope": "mcp:read",
        "jti": "j1",
    }
    token_one = jwt.encode(claims, "secret-one", algorithm="HS256", headers={"kid": "k1"})
    first = await verifier.verify(token_one, "mcp:read")
    assert first.subject == "alice"

    state["keys"] = {"k2": "secret-two"}
    token_two = jwt.encode(claims, "secret-two", algorithm="HS256", headers={"kid": "k2"})
    second = await verifier.verify(token_two, "mcp:read")
    assert second.subject == "alice"
