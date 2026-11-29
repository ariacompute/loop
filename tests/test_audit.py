"""Audit log and helpers."""

from __future__ import annotations

from loop.audit import SENSITIVE_DETAIL_KEYS, AuditLog, AuditEvent, fingerprint, redact, redact_detail, utc_now


def test_utc_now_and_fingerprint() -> None:
    assert "T" in utc_now()
    assert fingerprint(None) == "none"
    assert fingerprint("") == "none"
    assert fingerprint("abc") == fingerprint("abc")
    assert len(fingerprint("abc")) == 8


def test_redact() -> None:
    assert redact(None, "token") == "token:none"
    out = redact("secret-value", "token")
    assert out.startswith("token:sha256:")
    assert redact("", "peer") == "peer:none"


def test_audit_event_roundtrip() -> None:
    event = AuditEvent(
        layer="mcp", action="guard_check", decision="allow",
        subject="peer:sha256:abcd", reason_code="OK",
        detail={"x": 1},
    )
    d = event.to_dict()
    assert d["layer"] == "mcp"
    assert d["detail"] == {"x": 1}
    assert "seq" in d and "ts" in d


def test_redact_detail_recursive_boundary(tmp_path) -> None:
    assert redact_detail(None) == {}
    detail = {
        "tool": "loop.read_metrics",
        "subject": "dev-plaintext",
        "jti": None,
        "nested": {"access_token": "opaque-token", "task_id": fingerprint("raw-task"), "keep": 7},
        "items": [{"psk": "plain-psk", "safe": "keep", "task_id": "plain-task"}],
        "token": "token:sha256:abcd1234",
    }
    path = tmp_path / "audit.jsonl"
    log = AuditLog(str(path))
    event = log.record("mcp", "tool_execute", "allow", "peer:sha256:abcd1234", "OK", detail)
    redacted = event.to_dict()["detail"]

    assert redacted["tool"] == "loop.read_metrics"
    assert redacted["subject"] == redact("dev-plaintext", "subject")
    assert redacted["jti"] == "jti:none"
    assert redacted["nested"]["access_token"] == redact("opaque-token", "token")
    assert redacted["nested"]["task_id"] == fingerprint("raw-task")
    assert redacted["nested"]["keep"] == 7
    assert redacted["items"][0]["psk"] == redact("plain-psk", "psk")
    assert redacted["items"][0]["safe"] == "keep"
    assert redacted["items"][0]["task_id"] == fingerprint("plain-task")
    assert redacted["token"] == "token:sha256:abcd1234"
    # The caller's dict is not mutated; only the audit copy is redacted.
    assert detail["subject"] == "dev-plaintext"

    # A bare 8-hex value is only stable for task_id; for every other sensitive
    # key it must be re-hashed instead of passing through as "already redacted".
    bypass = {key: "a1b2c3d4" for key in SENSITIVE_DETAIL_KEYS if key != "task_id"}
    for key, value in redact_detail(bypass).items():
        assert value == f"{SENSITIVE_DETAIL_KEYS[key]}:sha256:{fingerprint('a1b2c3d4')}"

    text = path.read_text(encoding="utf-8")
    for secret in ("dev-plaintext", "opaque-token", "plain-psk", "raw-task"):
        assert secret not in text


def test_audit_log_record_and_query(tmp_path) -> None:
    path = tmp_path / "audit.jsonl"
    log = AuditLog(str(path), capacity=3)
    log.record("auth", "issue", "allow", "s1", "OK")
    log.record("mcp", "guard", "deny", "s2", "PEER")
    log.record("a2ui", "render", "allow", "s3", "OK")

    assert log.last_seq == 3
    recent = log.recent(limit=2)
    assert len(recent) == 2
    assert recent[-1].subject == "s3"

    since = log.since(1)
    assert len(since) == 2

    # persistence: JSONL written with no plaintext token
    text = path.read_text(encoding="utf-8")
    assert len(text.strip().splitlines()) == 3
    assert "s2" in text


def test_audit_log_ring_buffer(tmp_path) -> None:
    log = AuditLog(str(tmp_path / "a.jsonl"), capacity=2)
    log.record("l", "a", "allow", "s1", "OK")
    log.record("l", "a", "allow", "s2", "OK")
    log.record("l", "a", "allow", "s3", "OK")
    assert len(log.recent(100)) == 2
    assert log.last_seq == 3


def test_audit_log_no_path() -> None:
    log = AuditLog(None)
    log.record("l", "a", "allow", "s", "OK")
    assert log.last_seq == 1
    assert log.recent()[-1].subject == "s"
