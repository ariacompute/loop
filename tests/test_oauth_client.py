"""OAuth client: authorize URL, token exchange, refresh, revoke and error mapping."""

from __future__ import annotations

import httpx
import pytest

from loop.errors import LoopError
from loop.oauth.client import OAuthClient, TokenSet


def _client(handler) -> OAuthClient:
    transport = httpx.MockTransport(handler)
    http = httpx.AsyncClient(transport=transport)
    from loop.config import load_settings

    return OAuthClient(load_settings(), http_client=http)


async def test_token_set_from_response() -> None:
    ts = TokenSet.from_response(
        {"access_token": "at", "token_type": "Bearer", "expires_in": 300, "refresh_token": "rt", "scope": "mcp:read"}
    )
    assert ts.access_token == "at"
    assert ts.expires_in == 300
    assert ts.expires_at == ts.obtained_at + 300
    assert ts.is_expired() is False

    # expires_in <= 0 means no expiry
    ts2 = TokenSet.from_response({"access_token": "at"})
    assert ts2.is_expired() is False

    with pytest.raises(LoopError) as captured:
        TokenSet.from_response({"scope": "x"})
    assert captured.value.code == "INVALID_TOKEN_RESPONSE"


async def test_token_set_expired(monkeypatch) -> None:
    ts = TokenSet(access_token="a", expires_in=300, obtained_at=1000.0)
    monkeypatch.setattr("loop.oauth.client.time.time", lambda: 1306.0)
    assert ts.is_expired(10) is True


async def test_build_authorize_url() -> None:
    client = _client(lambda req: httpx.Response(200, json={"access_token": "x"}))
    url = client.build_authorize_url(state="st", code_challenge="cc", scopes=("mcp:read",), nonce="nn")
    assert url.startswith(client.settings.authorization_endpoint)
    assert "state=st" in url
    assert "code_challenge=cc" in url
    assert "scope=mcp%3Aread" in url
    assert "nonce=nn" in url
    assert "code_challenge_method=S256" in url
    assert "client_id=" in url

    without_nonce = client.build_authorize_url(state="st", code_challenge="cc")
    assert "nonce=" not in without_nonce


async def test_exchange_code_success() -> None:
    def handler(request):
        assert request.url.path.endswith("/token")
        return httpx.Response(
            200, json={"access_token": "at", "expires_in": 300, "scope": "mcp:read"}
        )

    client = _client(handler)
    ts = await client.exchange_code(code="c", code_verifier="v")
    assert ts.access_token == "at"


async def test_refresh_success() -> None:
    client = _client(lambda req: httpx.Response(200, json={"access_token": "at2", "expires_in": 300}))
    ts = await client.refresh(refresh_token="rt")
    assert ts.access_token == "at2"


async def test_revoke_returns_bool() -> None:
    client_ok = _client(lambda req: httpx.Response(200))
    assert await client_ok.revoke(token="t") is True
    client_bad = _client(lambda req: httpx.Response(400))
    assert await client_bad.revoke(token="t") is False


async def test_post_form_error_paths() -> None:
    client = _client(lambda req: httpx.Response(400, json={"error": "invalid_grant"}))
    with pytest.raises(LoopError) as captured:
        await client.exchange_code(code="c", code_verifier="v")
    assert captured.value.code == "AUTH_REJECTED"

    client2 = _client(lambda req: httpx.Response(400, content=b"plain text boom"))
    with pytest.raises(LoopError) as captured:
        await client2.exchange_code(code="c", code_verifier="v")
    assert captured.value.code == "AUTH_REJECTED"

    client3 = _client(lambda req: httpx.Response(200, content=b"not json"))
    with pytest.raises(LoopError) as captured:
        await client3.exchange_code(code="c", code_verifier="v")
    assert captured.value.code == "AUTH_BAD_RESPONSE"


async def test_post_form_network_error() -> None:
    def handler(request):
        raise httpx.ConnectError("down")

    client = _client(handler)
    with pytest.raises(LoopError) as captured:
        await client.exchange_code(code="c", code_verifier="v")
    assert captured.value.code == "AUTH_UPSTREAM_ERROR"


async def test_close(settings) -> None:
    client = _client(lambda req: httpx.Response(200, json={"access_token": "x"}))
    await client.close()
    await OAuthClient(settings, http_client=None).close()


async def test_default_client_created_when_none_injected(monkeypatch, settings) -> None:
    original = httpx.AsyncClient
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"access_token": "at", "expires_in": 300})
    )
    monkeypatch.setattr(
        "loop.oauth.client.httpx.AsyncClient",
        lambda *a, **k: original(transport=transport),
    )
    client = OAuthClient(settings, http_client=None)
    ts = await client.exchange_code(code="c", code_verifier="v")
    assert ts.access_token == "at"
    assert await client.revoke(token="t") is True
