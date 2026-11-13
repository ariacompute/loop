"""Token verifier edge cases: JWKS fetch, key rotation, scope shapes and rejection branches."""

from __future__ import annotations

import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from loop.errors import LoopError
from loop.oauth.verifier import (
    RevocationRegistry,
    TokenClaims,
    TokenVerifier,
    _extract_scopes,
    _normalise_keys,
)


def _build_jwk(priv):
    jwk = json.loads(RSAAlgorithm.to_jwk(priv.public_key()))
    jwk["kid"] = "k1"
    jwk["alg"] = "RS256"
    jwk["use"] = "sig"
    return priv, jwk


async def test_has_scope() -> None:
    claims = TokenClaims(subject="a", scopes=("mcp:read",), raw={})
    assert claims.has_scope("mcp:read") is True
    assert claims.has_scope("mcp:write") is False


def test_revocation_registry_none_jti() -> None:
    reg = RevocationRegistry()
    reg.revoke(None)
    assert reg.is_revoked(None) is False
    reg.revoke("j1")
    assert reg.is_revoked("j1") is True


async def test_no_jwks_source_raises() -> None:
    verifier = TokenVerifier(issuer="i", audience="a")
    with pytest.raises(LoopError) as captured:
        await verifier._load_keys()
    assert captured.value.code == "BAD_SIGNATURE"


async def test_jwks_fetch_and_verify() -> None:
    priv, jwk = _build_jwk(rsa.generate_private_key(public_exponent=65537, key_size=2048))

    async def handler(request):
        return httpx.Response(200, json={"keys": [jwk]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        verifier = TokenVerifier(
            issuer="http://iss", audience="aud", jwks_uri="http://iss/certs", http_client=client
        )
        now = int(time.time())
        token = jwt.encode(
            {"iss": "http://iss", "aud": "aud", "azp": "aud", "sub": "bob",
             "iat": now, "exp": now + 300, "scope": "mcp:read", "jti": "j1"},
            priv, algorithm="RS256", headers={"kid": "k1"},
        )
        claims = await verifier.verify(token, "mcp:read")
        assert claims.subject == "bob"


async def test_jwks_empty_keys_raises() -> None:
    async def handler(request):
        return httpx.Response(200, json={"keys": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        verifier = TokenVerifier(
            issuer="http://iss", audience="aud", jwks_uri="http://iss/certs", http_client=client
        )
        with pytest.raises(LoopError) as captured:
            await verifier._load_keys()
        assert captured.value.code == "BAD_SIGNATURE"


async def test_jwks_fetch_loop_error() -> None:
    async def handler(request):
        raise LoopError("X", "boom", 500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        verifier = TokenVerifier(
            issuer="http://iss", audience="aud", jwks_uri="http://iss/certs", http_client=client
        )
        with pytest.raises(LoopError):
            await verifier._load_keys()


async def test_jwks_fetch_network_error(monkeypatch) -> None:
    original = httpx.AsyncClient
    transport = httpx.MockTransport(lambda req: (_ for _ in ()).throw(RuntimeError("down")))
    monkeypatch.setattr(
        "loop.oauth.verifier.httpx.AsyncClient",
        lambda *a, **k: original(transport=transport),
    )
    verifier = TokenVerifier(issuer="http://iss", audience="aud", jwks_uri="http://iss/certs")
    with pytest.raises(LoopError) as captured:
        await verifier._load_keys()
    assert captured.value.code == "BAD_SIGNATURE"


async def test_async_keys_loader_and_kid_miss() -> None:
    priv, _ = _build_jwk(rsa.generate_private_key(public_exponent=65537, key_size=2048))
    pub = priv.public_key()
    state = {"pub": pub}

    async def loader():
        return {"k1": state["pub"]}

    verifier = TokenVerifier(issuer="http://iss", audience="aud", keys_loader=loader)
    now = int(time.time())
    token_k1 = jwt.encode(
        {"iss": "http://iss", "aud": "aud", "azp": "aud", "sub": "bob",
         "iat": now, "exp": now + 300, "scope": "mcp:read", "jti": "j1"},
        priv, algorithm="RS256", headers={"kid": "k1"},
    )
    claims = await verifier.verify(token_k1, "mcp:read")
    assert claims.subject == "bob"

    # kid not present in keys -> force refetch still misses -> BAD_SIGNATURE
    token_k2 = jwt.encode(
        {"iss": "http://iss", "aud": "aud", "azp": "aud", "sub": "bob",
         "iat": now, "exp": now + 300, "scope": "mcp:read", "jti": "j2"},
        priv, algorithm="RS256", headers={"kid": "k2"},
    )
    with pytest.raises(LoopError) as captured:
        await verifier.verify(token_k2, "mcp:read")
    assert captured.value.code == "BAD_SIGNATURE"


async def test_single_key_no_kid() -> None:
    priv, _ = _build_jwk(rsa.generate_private_key(public_exponent=65537, key_size=2048))
    pub = priv.public_key()
    verifier = TokenVerifier(issuer="http://iss", audience="aud", keys_loader=lambda: {"only": pub})
    now = int(time.time())
    token = jwt.encode(
        {"iss": "http://iss", "aud": "aud", "azp": "aud", "sub": "bob",
         "iat": now, "exp": now + 300, "scope": "mcp:read", "jti": "j1"},
        priv, algorithm="RS256",
    )
    claims = await verifier.verify(token, "mcp:read")
    assert claims.subject == "bob"


async def test_invalid_header_and_unsupported_alg() -> None:
    verifier = TokenVerifier(issuer="i", audience="a", keys_loader=lambda: {})
    with pytest.raises(LoopError) as captured:
        await verifier.verify("not.a.jwt", "mcp:read")
    assert captured.value.code == "BAD_SIGNATURE"

    token = jwt.encode({"sub": "x"}, "secret", algorithm="HS512", headers={"kid": "k"})
    with pytest.raises(LoopError) as captured:
        await verifier.verify(token, "mcp:read")
    assert captured.value.code == "BAD_SIGNATURE"


async def test_missing_required_claim() -> None:
    from loop.oauth.dev_provider import DevAuthProvider

    dev = DevAuthProvider(issuer="http://iss", audience="aud")
    verifier = TokenVerifier(issuer="http://iss", audience="aud", keys_loader=dev.keys)
    now = int(time.time())
    token = jwt.encode(
        {"iss": "http://iss", "aud": "aud", "azp": "aud", "sub": "bob",
         "exp": now + 300, "scope": "mcp:read", "jti": "j1"},
        dev.secret, algorithm="HS256", headers={"kid": dev.kid},
    )
    with pytest.raises(LoopError) as captured:
        await verifier.verify(token, "mcp:read")
    assert captured.value.code == "BAD_SIGNATURE"


def test_extract_scopes_shapes() -> None:
    assert _extract_scopes({"scope": "a b"}) == ("a", "b")
    assert _extract_scopes({"scope": ["a", "b"]}) == ("a", "b")
    assert _extract_scopes({}) == ()
    assert _extract_scopes({"scope": "", "scp": ["x"]}) == ("x",)


def test_normalise_non_mapping_value() -> None:
    obj = object()
    keys = _normalise_keys({"k1": obj})
    assert keys["k1"] is obj
