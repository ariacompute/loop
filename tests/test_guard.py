"""Two-gate verification: five assertion classes; AND semantics, a single gate failure must not pass."""

from __future__ import annotations


async def test_allow_both(runtime, issued) -> None:
    result = await runtime.guard.verify_request(
        runtime.settings.agent_peer_key, issued["access_token"], "mcp:read"
    )
    assert result.allowed is True
    assert result.network_gate is True
    assert result.auth_gate is True
    assert result.reason_code == "OK"
    assert "mcp:read" in result.scopes


async def test_deny_missing_token(runtime) -> None:
    result = await runtime.guard.verify_request(
        runtime.settings.agent_peer_key, None, "mcp:read"
    )
    assert result.allowed is False
    assert result.network_gate is True
    assert result.auth_gate is False
    assert result.reason_code == "NO_TOKEN"


async def test_deny_scope(runtime, issued) -> None:
    result = await runtime.guard.verify_request(
        runtime.settings.agent_peer_key, issued["access_token"], "mcp:write"
    )
    assert result.allowed is False
    assert result.network_gate is True
    assert result.auth_gate is False
    assert result.reason_code == "SCOPE_DENIED"


async def test_deny_revoked(runtime, issued) -> None:
    runtime.verifier.revoke(issued["jti"])
    result = await runtime.guard.verify_request(
        runtime.settings.agent_peer_key, issued["access_token"], "mcp:read"
    )
    assert result.allowed is False
    assert result.auth_gate is False
    assert result.reason_code == "TOKEN_REVOKED"


async def test_deny_peer_not_allowed(runtime, issued) -> None:
    result = await runtime.guard.verify_request("peer-not-in-allowlist", issued["access_token"], "mcp:read")
    assert result.allowed is False
    assert result.network_gate is False
    assert result.reason_code == "PEER_NOT_ALLOWED"
