"""tailcat binary location, version probe and requirement gate."""

from __future__ import annotations

import subprocess
from unittest.mock import MagicMock

import pytest

from loop.config import load_settings
from loop.errors import TAILCAT_MISSING, TAILCAT_VERSION_MISMATCH, LoopError
from loop.tailcat import binary


def _settings(**overrides) -> object:
    env = {
        "LOOP_AUTH_MODE": "dev",
        "LOOP_ALLOW_INSECURE_TUNNEL": "1",
        "LOOP_AUDIT_PATH": "/tmp/a.jsonl",
        "LOOP_ALLOWED_PEERS_FILE": "/tmp/p.txt",
        "LOOP_TAILCAT_BIN": "./bin/tailcat",
        "LOOP_TAILCAT_VERSION_PREFIX": "tailcat",
    }
    env.update(overrides)
    return load_settings(env)


def test_resolve_path() -> None:
    assert binary.resolve_path(_settings(LOOP_TAILCAT_BIN="/abs/tailcat")).is_absolute()
    rel = binary.resolve_path(_settings(LOOP_TAILCAT_BIN="bin/tc"))
    assert rel.name == "tc"


def test_read_version(monkeypatch) -> None:
    fake = MagicMock()
    fake.returncode = 0
    fake.stdout = "tailcat v1.2.3\n"
    fake.stderr = ""
    monkeypatch.setattr(binary.subprocess, "run", lambda *a, **k: fake)
    assert binary.read_version("/bin/tailcat") == "tailcat v1.2.3"


def test_read_version_fallback_then_fail(monkeypatch) -> None:
    calls = {"n": 0}

    def fake_run(args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("no")
        if calls["n"] == 2:
            raise subprocess.SubprocessError("no")
        out = MagicMock()
        out.returncode = 0
        out.stdout = "tailcat 9.9\n"
        out.stderr = ""
        return out

    monkeypatch.setattr(binary.subprocess, "run", fake_run)
    assert binary.read_version("/bin/tailcat") == "tailcat 9.9"

    monkeypatch.setattr(binary.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert binary.read_version("/bin/tailcat") is None


def test_read_version_ignores_nonzero_exit(monkeypatch) -> None:
    fake = MagicMock()
    fake.returncode = 1
    fake.stdout = "tailcat v1.2.3\n"
    fake.stderr = "failure"
    monkeypatch.setattr(binary.subprocess, "run", lambda *a, **k: fake)
    assert binary.read_version("/bin/tailcat") is None


def test_locate_via_which(monkeypatch) -> None:
    monkeypatch.setattr(binary.shutil, "which", lambda name: "/usr/bin/tailcat")
    assert binary.locate(_settings(LOOP_TAILCAT_BIN="missing")) == "/usr/bin/tailcat"


def test_locate_returns_existing_executable(tmp_path) -> None:
    exe = tmp_path / "tailcat"
    exe.write_text("x")
    exe.chmod(0o755)
    settings = _settings(LOOP_TAILCAT_BIN=str(exe))
    assert binary.locate(settings) == str(exe)
    result = binary.probe(settings)
    assert result.found is True and result.executable is True


def test_probe_not_found() -> None:
    result = binary.probe(_settings(LOOP_TAILCAT_BIN="/no/such/tailcat"))
    assert result.found is False
    assert result.matches is False
    d = result.to_dict()
    assert d["found"] is False


def test_probe_not_executable(monkeypatch) -> None:
    monkeypatch.setattr(binary, "locate", lambda s: "/x/tailcat")
    monkeypatch.setattr(binary.os, "access", lambda p, m: False)
    result = binary.probe(_settings())
    assert result.found is True
    assert result.executable is False


def test_probe_version_mismatch_and_match(monkeypatch) -> None:
    monkeypatch.setattr(binary, "locate", lambda s: "/x/tailcat")
    monkeypatch.setattr(binary.os, "access", lambda p, m: True)

    monkeypatch.setattr(binary, "read_version", lambda p, **k: "otherprefix 1.0")
    mismatch = binary.probe(_settings())
    assert mismatch.matches is False
    assert "does not match" in mismatch.message

    monkeypatch.setattr(binary, "read_version", lambda p, **k: "v2 tailcat 1.0")
    assert binary.probe(_settings()).matches is False

    monkeypatch.setattr(binary, "read_version", lambda p, **k: "tailcat 1.0")
    ok = binary.probe(_settings())
    assert ok.matches is True


def test_require_branches(monkeypatch) -> None:
    from loop.tailcat.binary import BinaryProbe

    def fake_probe(result):
        monkeypatch.setattr(binary, "probe", lambda s: result)

    fake_probe(BinaryProbe(path="/x", found=False, executable=False, version=None, matches=False, message="nf"))
    with pytest.raises(LoopError) as cap:
        binary.require(_settings())
    assert cap.value.code == TAILCAT_MISSING

    fake_probe(BinaryProbe(path="/x", found=True, executable=False, version=None, matches=False, message="ne"))
    with pytest.raises(LoopError) as cap:
        binary.require(_settings())
    assert cap.value.code == TAILCAT_MISSING

    fake_probe(BinaryProbe(path="/x", found=True, executable=True, version="x", matches=False, message="mm"))
    with pytest.raises(LoopError) as cap:
        binary.require(_settings())
    assert cap.value.code == TAILCAT_VERSION_MISMATCH

    fake_probe(BinaryProbe(path="/x", found=True, executable=True, version="tailcat 1", matches=True, message="ok"))
    assert binary.require(_settings()) == "/x"
