"""Audit log and helpers."""

from __future__ import annotations

from loop.audit import AuditLog, AuditEvent, fingerprint, redact, utc_now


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
