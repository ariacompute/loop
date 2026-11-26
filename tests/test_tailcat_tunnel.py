"""tailcat tunnel wrapper: command building, lifecycle and loopback proxy."""

from __future__ import annotations

import subprocess
import socket
import threading

import pytest

from loop.errors import CONFIG_INVALID, TAILCAT_MISSING, LoopError
from loop.tailcat import TailcatTunnel, TunnelSpec, build_forward_command, port_open


class FakeFile:
    def __init__(self, data: bytes = b"") -> None:
        self._data = data
        self.closed = False

    def seek(self, *a, **k) -> None:  # pragma: no cover - exercised directly
        pass

    def read(self) -> bytes:
        return self._data

    def close(self) -> None:
        self.closed = True


class FakeFileRaisingSeek(FakeFile):
    def seek(self, *a, **k) -> None:
        raise OSError("closed")


class FakeProc:
    def __init__(self, returncode=None, wait_raises=False) -> None:
        self.returncode = returncode
        self._wait_raises = wait_raises

    def poll(self):
        return self.returncode

    def terminate(self) -> None:
        if self.returncode is None:
            self.returncode = 0

    def wait(self, timeout=None) -> None:
        if self._wait_raises:
            raise subprocess.TimeoutExpired("p", 3)

    def kill(self) -> None:
        self.returncode = 0


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_build_forward_command() -> None:
    spec = TunnelSpec(address="tcABC", local_port=9200, upstream_host="h", upstream_port=9100)
    cmd = build_forward_command("/bin/tailcat", spec)
    assert cmd[0] == "/bin/tailcat"
    assert "forward" in cmd
    assert "9200" in cmd

    custom = build_forward_command("/bin/tc", spec, template="{bin} run {upstream}")
    assert custom == ["/bin/tc", "run", "h:9100"]

    import os

    os.environ["LOOP_TAILCAT_FORWARD_ARGS"] = "{bin} custom {port}"
    try:
        env_cmd = build_forward_command("/bin/tc", spec)
        assert env_cmd == ["/bin/tc", "custom", "9200"]
    finally:
        del os.environ["LOOP_TAILCAT_FORWARD_ARGS"]


def test_build_forward_command_accepts_wireguard_nodekey() -> None:
    nodekey = "nodekey:" + "a" * 64
    spec = TunnelSpec(address="tcABC", allowed_peers=(nodekey,))
    assert build_forward_command("/bin/tailcat", spec)[-2:] == ["--allow", nodekey]
    with pytest.raises(LoopError) as cap:
        build_forward_command("/bin/tailcat", TunnelSpec(address="tcABC", allowed_peers=("nodekey:short",)))
    assert cap.value.code == CONFIG_INVALID


def test_psk_env_cannot_override_child_environment() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234, psk_env="PATH")
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="secret", checker=lambda *a: True)
    with pytest.raises(LoopError) as cap:
        tunnel.start()
    assert cap.value.code == CONFIG_INVALID


def test_set_allowed_peers_rebuilds_tailcat_argv(monkeypatch) -> None:
    commands: list[list[str]] = []

    def fake_popen(command, **kwargs):
        commands.append(command)
        return FakeProc(returncode=None)

    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", fake_popen)
    spec = TunnelSpec(address="tcX", local_port=1234, allowed_peers=("peer-a", "peer-b"), psk_env="LOOP_TEST_PSK")
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="psk", checker=lambda *a: True)
    tunnel.start()
    tunnel.set_allowed_peers(["peer-a"])
    assert len(commands) == 2
    assert commands[-1][-2:] == ["--allow", "peer-a"]
    assert "peer-b" not in commands[-1]
    assert tunnel.spec.allowed_peers == ("peer-a",)
    tunnel.close()


def test_set_allowed_peers_without_tailcat_process_only_updates_spec() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234, allowed_peers=("peer-a",))
    tunnel = TailcatTunnel(spec, allow_insecure=True)
    tunnel.set_allowed_peers([])
    assert tunnel.spec.allowed_peers == ()
    assert tunnel.mode == "pending"


def test_properties_and_health_pending() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, binary_path=None, allow_insecure=False)
    assert tunnel.mode == "pending"
    assert tunnel.local_endpoint == "127.0.0.1:1234"
    assert tunnel.health() is False
    status = tunnel.status()
    assert status["mode"] == "pending"
    assert status["e2e_encrypted"] is False


def test_start_without_binary_or_insecure_raises() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, binary_path=None, allow_insecure=False)
    with pytest.raises(LoopError) as cap:
        tunnel.start()
    assert cap.value.code == TAILCAT_MISSING


def test_health_insecure_server_none() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, allow_insecure=True)
    tunnel._mode = "insecure-loopback"
    tunnel._server = None
    assert tunnel.health() is False


def test_lifecycle_success(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_popen(command, **kwargs):
        captured["command"] = command
        captured["env"] = kwargs["env"]
        return FakeProc(returncode=None)

    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", fake_popen)
    checker_calls = {"n": 0}

    def checker(host, port, timeout):
        checker_calls["n"] += 1
        return checker_calls["n"] > 1  # fail once, then ready -> exercise sleep path

    spec = TunnelSpec(
        address="tcX", local_port=1234, allowed_peers=("peer-a", "peer-b"), psk_env="LOOP_TEST_PSK"
    )
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="test-psk", checker=checker)
    endpoint = tunnel.start()
    assert endpoint == "127.0.0.1:1234"
    assert captured["command"][-4:] == ["--allow", "peer-a", "--allow", "peer-b"]
    child_env = captured["env"]
    assert child_env["LOOP_TEST_PSK"] == "test-psk"
    assert set(child_env) <= {
        "PATH", "HOME", "LANG", "LC_ALL", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
        "SSL_CERT_FILE", "TAILCAT_DERPMAP_URL", "LOOP_TEST_PSK",
    }
    assert tunnel.mode == "tailcat"
    assert tunnel.health() is True
    status = tunnel.status()
    assert status["ready"] is True
    assert status["e2e_encrypted"] is True
    tunnel.close()
    assert tunnel.mode == "closed"


def test_lifecycle_early_exit(monkeypatch) -> None:
    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", lambda *a, **k: FakeProc(returncode=1))
    monkeypatch.setattr("loop.tailcat.tunnel.tempfile.TemporaryFile", lambda *a, **k: FakeFile(b"early failure"))
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="test-psk", checker=lambda *a: False)
    with pytest.raises(LoopError) as cap:
        tunnel.start()
    assert cap.value.code == TAILCAT_MISSING
    assert "early failure" in cap.value.message


def test_lifecycle_wait_timeout_kills(monkeypatch) -> None:
    monkeypatch.setattr(
        "loop.tailcat.tunnel.subprocess.Popen", lambda *a, **k: FakeProc(returncode=None, wait_raises=True)
    )
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="test-psk", checker=lambda *a: True)
    tunnel.start()
    tunnel.close()  # wait raises -> kill path
    assert tunnel.mode == "closed"


def test_tailcat_requires_psk_and_safe_peer_keys(monkeypatch) -> None:
    monkeypatch.delenv("LOOP_TAILCAT_PSK", raising=False)
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", checker=lambda *a: True)
    with pytest.raises(LoopError) as cap:
        tunnel.start()
    assert cap.value.code == CONFIG_INVALID

    unsafe = TunnelSpec(address="tcX", local_port=1234, allowed_peers=("--inject",), psk_env="BAD-ENV")
    with pytest.raises(LoopError) as cap:
        build_forward_command("/bin/tailcat", unsafe)
    assert cap.value.code == CONFIG_INVALID

    bad_env = TunnelSpec(address="tcX", local_port=1234, psk_env="BAD-ENV")
    tunnel = TailcatTunnel(bad_env, binary_path="/bin/tailcat", checker=lambda *a: True)
    with pytest.raises(LoopError) as cap:
        tunnel.start()
    assert cap.value.code == CONFIG_INVALID


def test_stderr_tail() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, allow_insecure=False)
    tunnel._stderr_file = FakeFile(b"something went wrong")
    assert tunnel._stderr_tail() == "something went wrong"
    tunnel._stderr_file = None
    assert tunnel._stderr_tail() == ""
    tunnel._stderr_file = FakeFileRaisingSeek()
    assert tunnel._stderr_tail() == ""


def test_context_manager() -> None:
    upstream = socket.socket()
    upstream.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    upstream.bind(("127.0.0.1", 0))
    upstream.listen(8)
    upstream.settimeout(0.2)
    upstream_port = int(upstream.getsockname()[1])
    stop = threading.Event()

    def echo():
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

    threading.Thread(target=echo, daemon=True).start()
    spec = TunnelSpec(address="tc" + "A" * 32, local_port=_free_port(), upstream_port=upstream_port)
    try:
        with TailcatTunnel(spec, binary_path=None, allow_insecure=True) as tunnel:
            assert tunnel.mode == "insecure-loopback"
    finally:
        stop.set()
        upstream.close()


def test_port_open() -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        port = int(s.getsockname()[1])
        assert port_open("127.0.0.1", port, 0.2) is True
    assert port_open("127.0.0.1", 1, 0.1) is False


def test_wait_ready_timeout(monkeypatch) -> None:
    calls = {"n": 0}

    def fake_time() -> float:
        calls["n"] += 1
        return 0 if calls["n"] == 1 else 1000

    monkeypatch.setattr("loop.tailcat.tunnel.time.time", fake_time)
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="test-psk")
    tunnel._checker = lambda *a: False
    with pytest.raises(LoopError) as captured:
        tunnel._wait_ready(timeout=8.0)
    assert captured.value.code == TAILCAT_MISSING


def test_health_tailcat_process_exited() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="test-psk")
    tunnel._mode = "tailcat"
    tunnel._process = FakeProc(returncode=1)
    tunnel._checker = lambda *a: True
    assert tunnel.health() is False
