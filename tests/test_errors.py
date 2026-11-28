"""LoopError behavior and error-code constants."""

from __future__ import annotations

from loop import errors
from loop.errors import BAD_SIGNATURE, PLUGIN_RESULT_INVALID, LoopError


def test_loop_error_payload_and_str() -> None:
    err = LoopError(BAD_SIGNATURE, "boom", 401, {"extra": 1})
    assert err.code == BAD_SIGNATURE
    assert err.http_status == 401
    assert err.message == "boom"
    assert err.detail == {"extra": 1}
    assert err.to_payload() == {
        "code": BAD_SIGNATURE,
        "message": "boom",
        "detail": {"extra": 1},
    }
    assert str(err) == f"[{BAD_SIGNATURE}] boom"


def test_reason_codes_are_registered_constants() -> None:
    codes = {
        name: value
        for name, value in vars(errors).items()
        if name.isupper() and isinstance(value, str)
    }
    assert codes == {name: name for name in codes}
    for name in (
        "AUTH_REJECTED",
        "MCP_UNREACHABLE",
        "BAD_ADDRESS",
        "GATE_PENDING",
        "NO_GAIN",
        "ADAPTER_UNKNOWN",
        "A2UI_UNSAFE_KEY",
        "PLUGIN_RESULT_INVALID",
        "PG_MIGRATION_FAILED",
    ):
        assert name in codes
    assert PLUGIN_RESULT_INVALID == "PLUGIN_RESULT_INVALID"


def test_loop_error_default_detail() -> None:
    err = LoopError("X", "msg")
    assert err.detail == {}
    assert err.http_status == 400
