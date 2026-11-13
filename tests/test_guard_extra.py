"""Guard extras: missing peer, no-audit path and module-level helper."""

from __future__ import annotations

from loop.audit import AuditLog
from loop.mcp.guard import Guard, GuardResult, verify_request


async def test_missing_peer_denied(runtime) -> None:
    guard = Guard(runtime.verifier, allowed_peers=[runtime.settings.agent_peer_key])
    result = await guard.verify_request(None, "token", "mcp:read")
    assert result.allowed is False
    assert result.network_gate is False
    assert result.reason_code == "NO_PEER"


async def test_no_audit_short_circuits_record(runtime, issued) -> None:
    guard = Guard(runtime.verifier, allowed_peers=[runtime.settings.agent_peer_key], audit=None)
    result = await guard.verify_request(None, issued["access_token"], "mcp:read")
    assert result.reason_code == "NO_PEER"


async def test_module_level_verify_request(runtime, issued) -> None:
    result = await verify_request(
        runtime.settings.agent_peer_key,
        issued["access_token"],
        "mcp:read",
        verifier=runtime.verifier,
        allowed_peers=[runtime.settings.agent_peer_key],
        audit=AuditLog(None),
    )
    assert isinstance(result, GuardResult)
    assert result.allowed is True


def test_guard_helpers() -> None:
    guard = Guard(None, allowed_peers=["a", "b"])
    assert guard.allowed_peers == ("a", "b")
    guard.set_allowed_peers(["c"])
    assert guard.allowed_peers == ("c",)
    assert guard.required_scope == "mcp:read"
