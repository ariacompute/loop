"""tailcat out-of-band address parsing and persistence."""

from __future__ import annotations

import pytest

from loop.errors import LoopError
from loop.tailcat import address

BAD_ADDRESS = "BAD_ADDRESS"


def test_parse_and_to_dict() -> None:
    info = address.parse("tc" + "A" * 40)
    assert info.fingerprint
    assert info.length == 42
    d = info.to_dict()
    assert d["fingerprint"] == info.fingerprint
    assert d["redacted"].startswith("tc:sha256:")


def test_redacted_and_length() -> None:
    info = address.parse("tc" + "B" * 32)
    assert info.length == 34
    assert "…" in info.redacted()


def test_read_address_missing_file() -> None:
    with pytest.raises(LoopError) as captured:
        address.read_address("/no/such/file.tc")
    assert captured.value.code == BAD_ADDRESS
    assert captured.value.http_status == 404


def test_write_and_read_roundtrip(tmp_path) -> None:
    path = tmp_path / "addr.tc"
    address.write_address(str(path), "tc" + "C" * 40)
    info = address.read_address(str(path))
    assert info.fingerprint == address.parse("tc" + "C" * 40).fingerprint


def test_load_allowed_peers(tmp_path) -> None:
    path = tmp_path / "peers.txt"
    path.write_text("peer-a\npeer-b\n\n", encoding="utf-8")
    assert address.load_allowed_peers(str(path)) == ("peer-a", "peer-b")
