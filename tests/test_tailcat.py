"""Network layer: address parsing, allow-list reading, command construction, missing binary and loopback proxy."""

from __future__ import annotations

import socket
import threading

import pytest

from loop.config import load_settings
from loop.errors import LoopError
from loop.tailcat import (
    TailcatTunnel,
    TunnelSpec,
    build_forward_command,
    load_allowed_peers,
    parse,
    read_address,
    write_address,
)
from loop.tailcat.binary import probe, require


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_parse_valid_address() -> None:
    info = parse("tc" + "A" * 40)
    assert info.length == 42
    assert info.redacted().startswith("tc:sha256:")
    assert info.raw.startswith("tc")


def test_parse_invalid_address() -> None:
    with pytest.raises(LoopError):
        parse("http://example.com/not-a-tunnel")
    with pytest.raises(LoopError):
        parse("")


def test_write_and_read_address(tmp_path) -> None:
    path = tmp_path / "addr.txt"
    write_address(path, "tc" + "B" * 40)
    assert read_address(path).raw.startswith("tc")


def test_load_allowed_peers(tmp_path) -> None:
    path = tmp_path / "peers.txt"
    path.write_text("# comment\npeer-a\n\npeer-b\n", encoding="utf-8")
    assert load_allowed_peers(path) == ("peer-a", "peer-b")
    assert load_allowed_peers(tmp_path / "missing.txt") == ()


def test_build_forward_command() -> None:
    spec = TunnelSpec(address="tcABC", local_port=9200)
    command = build_forward_command("/bin/tailcat", spec)
    assert command[0] == "/bin/tailcat"
    assert "forward" in command
    assert "9200:9100" in command
    assert "tcABC" in command


def test_missing_binary_is_hard_error(monkeypatch) -> None:
    monkeypatch.setenv("LOOP_TAILCAT_BIN", "/nonexistent/definitely-missing-tailcat")
    settings = load_settings()
    result = probe(settings)
    assert result.found is False
    with pytest.raises(LoopError) as captured:
        require(settings)
    assert captured.value.code == "TAILCAT_MISSING"


def test_insecure_tunnel_proxies_traffic() -> None:
    upstream = socket.socket()
    upstream.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    upstream.bind(("127.0.0.1", 0))
    upstream.listen(8)
    upstream.settimeout(0.2)
    upstream_port = int(upstream.getsockname()[1])
    stop = threading.Event()

    def echo_loop() -> None:
        # The health probe also opens a connection, so accept in a loop
        while not stop.is_set():
            try:
                conn, _ = upstream.accept()
            except socket.timeout:
                continue
            try:
                data = conn.recv(64)
                if data:
                    conn.sendall(b"echo:" + data)
            finally:
                conn.close()

    threading.Thread(target=echo_loop, daemon=True).start()

    local_port = _free_port()
    spec = TunnelSpec(
        address="tc" + "A" * 32, local_port=local_port, upstream_port=upstream_port
    )
    tunnel = TailcatTunnel(spec, binary_path=None, allow_insecure=True)
    try:
        tunnel.start()
        assert tunnel.health() is True
        assert tunnel.status()["e2e_encrypted"] is False
        with socket.create_connection(("127.0.0.1", local_port), timeout=3) as conn:
            conn.sendall(b"hi")
            assert conn.recv(64) == b"echo:hi"
    finally:
        stop.set()
        tunnel.close()
        upstream.close()
