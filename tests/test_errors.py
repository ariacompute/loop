"""LoopError behavior and error-code constants."""

from __future__ import annotations

from loop.errors import BAD_SIGNATURE, LoopError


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


def test_loop_error_default_detail() -> None:
    err = LoopError("X", "msg")
    assert err.detail == {}
    assert err.http_status == 400
