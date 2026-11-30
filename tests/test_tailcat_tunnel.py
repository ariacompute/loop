"""tailcat tunnel wrapper: command building, lifecycle and loopback proxy."""

from __future__ import annotations

import os
import socket
import subprocess
import threading

import pytest

from loop.errors import CONFIG_INVALID, INTERNAL_ERROR, TAILCAT_MISSING, LoopError
from loop.tailcat import (
    TailcatTunnel,
    TunnelSpec,
    build_forward_command,
    build_serve_command,
    find_address,
    port_open,
)

NODEKEY = "nodekey:" + "a" * 64
SERVE_LINE = b"\xf0\x9f\x90\x88 Server listening with new address: tcABCDEF1234567890\n"
ADDRESS = "tcABCDEF1234567890"


class FakeFile:
    def __init__(self, data: bytes = b"") -> None:
        self._data = data
        self.closed = False
        self._pos = 0

    def seek(self, *a, **k) -> None:  # pragma: no cover - exercised directly
        self._pos = 0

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


def _fake_popen_factory(commands: list[list[str]], serve_output: bytes = SERVE_LINE):
    def fake_popen(command, **kwargs):
        commands.append(command)
        if command[1] == "serve":
            kwargs["stdout"].write(serve_output)
            kwargs["stdout"].flush()
        return FakeProc(returncode=None)

    return fake_popen


def test_build_forward_command() -> None:
    spec = TunnelSpec(address="tcABC", local_port=9200, upstream_host="h", upstream_port=9100)
    cmd = build_forward_command("/bin/tailcat", spec)
    assert cmd == ["/bin/tailcat", "forward", "tcABC", "9200:9100"]

    custom = build_forward_command("/bin/tc", spec, template="{bin} run {upstream}")
    assert custom == ["/bin/tc", "run", "h:9100"]

    os.environ["LOOP_TAILCAT_FORWARD_ARGS"] = "{bin} custom {port}"
    try:
        env_cmd = build_forward_command("/bin/tc", spec)
        assert env_cmd == ["/bin/tc", "custom", "9200"]
    finally:
        del os.environ["LOOP_TAILCAT_FORWARD_ARGS"]


def test_build_serve_command_enforces_nodekeys() -> None:
    spec = TunnelSpec(address="", upstream_port=9100, allowed_peers=(NODEKEY,))
    cmd = build_serve_command("/bin/tailcat", spec)
    assert cmd == ["/bin/tailcat", "serve", f"--allow={NODEKEY}", "--key=new", "9100"]

    two = TunnelSpec(address="", allowed_peers=(NODEKEY, NODEKEY.replace("a", "b")))
    assert f"--allow={NODEKEY},{NODEKEY.replace('a', 'b')}" in build_serve_command("/bin/tc", two)

    assert build_serve_command("/bin/tc", spec, template="{bin} s {allow}") == [
        "/bin/tc", "s", NODEKEY,
    ]
    os.environ["LOOP_TAILCAT_SERVE_ARGS"] = "{bin} env-serve {upstream_port}"
    try:
        assert build_serve_command("/bin/tc", spec) == ["/bin/tc", "env-serve", "9100"]
    finally:
        del os.environ["LOOP_TAILCAT_SERVE_ARGS"]

    assert "--allow=none" in build_serve_command("/bin/tailcat", TunnelSpec(address=""))
    with pytest.raises(LoopError) as invalid:
        build_serve_command("/bin/tailcat", TunnelSpec(address="", allowed_peers=("nodekey:short",)))
    assert invalid.value.code == CONFIG_INVALID


def test_find_address() -> None:
    assert find_address("no address here") is None
    assert find_address("listening with new address: tcTOO-SHORT\n") is None
    assert find_address(SERVE_LINE.decode()) == ADDRESS


def test_psk_env_cannot_override_child_environment() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234, psk_env="PATH")
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="secret", checker=lambda *a: True)
    with pytest.raises(LoopError) as cap:
        tunnel.start()
    assert cap.value.code == CONFIG_INVALID


def test_set_allowed_peers_rebuilds_tailcat_argv(monkeypatch, tmp_path) -> None:
    commands: list[list[str]] = []
    monkeypatch.setattr(
        "loop.tailcat.tunnel.subprocess.Popen", _fake_popen_factory(commands)
    )
    address_file = tmp_path / "tailcat.addr"
    spec = TunnelSpec(
        address="", local_port=1234, allowed_peers=(NODEKEY,),
        psk_env="LOOP_TEST_PSK", address_file=str(address_file),
    )
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="psk", checker=lambda *a: True)
    tunnel.start()
    assert len(commands) == 2
    assert commands[0][:3] == ["/bin/tailcat", "serve", f"--allow={NODEKEY}"]
    assert commands[1] == ["/bin/tailcat", "forward", ADDRESS, "1234:9100"]
    assert address_file.read_text().strip() == ADDRESS
    assert oct(address_file.stat().st_mode & 0o777) == "0o600"

    replacement = NODEKEY.replace("a", "c")
    tunnel.set_allowed_peers([replacement])
    assert len(commands) == 4
    assert commands[2][2] == f"--allow={replacement}"
    assert tunnel.spec.allowed_peers == (replacement,)
    assert tunnel.status()["allow_enforced_by"] == "tailcat-serve"
    tunnel.set_allowed_peers([])
    assert commands[4][2] == "--allow=none"
    tunnel.close()


def test_set_allowed_peers_rejects_bad_nodekey_without_stopping_serve(
    monkeypatch, tmp_path
) -> None:
    commands: list[list[str]] = []
    monkeypatch.setattr(
        "loop.tailcat.tunnel.subprocess.Popen", _fake_popen_factory(commands)
    )
    spec = TunnelSpec(
        address="", local_port=1234, allowed_peers=(NODEKEY,),
        psk_env="LOOP_TEST_PSK", address_file=str(tmp_path / "tailcat.addr"),
    )
    tunnel = TailcatTunnel(
        spec, binary_path="/bin/tailcat", psk_value="psk", serve_timeout=0.05,
        checker=lambda *a: True,
    )
    tunnel.start()
    assert len(commands) == 2

    with pytest.raises(LoopError) as cap:
        tunnel.set_allowed_peers(["nodekey:short"])
    assert cap.value.code == CONFIG_INVALID
    # Pre-validation happens before close(): the running serve is untouched.
    assert len(commands) == 2
    assert tunnel.spec.allowed_peers == (NODEKEY,)
    assert tunnel.status()["rebuild_error"] is None
    tunnel.close()


def test_set_allowed_peers_rolls_back_after_rebuild_failure(monkeypatch) -> None:
    commands: list[list[str]] = []
    serve_calls = [0]

    def flaky_popen(command, **kwargs):
        commands.append(command)
        if command[1] == "serve":
            serve_calls[0] += 1
            # The second serve (the rebuild) never publishes an address.
            if serve_calls[0] != 2:
                kwargs["stdout"].write(SERVE_LINE)
                kwargs["stdout"].flush()
        return FakeProc()

    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", flaky_popen)
    spec = TunnelSpec(address="", local_port=1234, allowed_peers=(NODEKEY,), psk_env="LOOP_TEST_PSK")
    tunnel = TailcatTunnel(
        spec, binary_path="/bin/tailcat", psk_value="psk", serve_timeout=0.05,
        checker=lambda *a: True,
    )
    tunnel.start()
    assert tunnel.spec.address == ADDRESS

    with pytest.raises(LoopError) as cap:
        tunnel.set_allowed_peers([NODEKEY.replace("a", "b")])
    assert cap.value.code == TAILCAT_MISSING
    assert tunnel.spec.allowed_peers == (NODEKEY,)
    assert tunnel.spec.address == ADDRESS
    assert tunnel.status()["rebuild_error"] == "TAILCAT_MISSING"
    assert tunnel.mode == "tailcat"
    assert f"--allow={NODEKEY}" in commands[-2]
    tunnel.close()


def test_set_allowed_peers_rollback_can_also_fail(monkeypatch) -> None:
    commands: list[list[str]] = []
    serve_calls = [0]

    def broken_popen(command, **kwargs):
        commands.append(command)
        if command[1] == "serve":
            serve_calls[0] += 1
            if serve_calls[0] == 1:
                kwargs["stdout"].write(SERVE_LINE)
                kwargs["stdout"].flush()
        return FakeProc()

    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", broken_popen)
    spec = TunnelSpec(address="", local_port=1234, allowed_peers=(NODEKEY,), psk_env="LOOP_TEST_PSK")
    tunnel = TailcatTunnel(
        spec, binary_path="/bin/tailcat", psk_value="psk", serve_timeout=0.05,
        checker=lambda *a: True,
    )
    tunnel.start()
    with pytest.raises(LoopError):
        tunnel.set_allowed_peers([NODEKEY.replace("a", "b")])
    assert tunnel.spec.allowed_peers == (NODEKEY,)
    assert tunnel.status()["rebuild_error"] == "TAILCAT_MISSING"
    assert tunnel.mode == "closed"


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
    assert status["allow_enforced_by"] == "mcp.guard"
    assert status["address_fingerprint"] is None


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
        if command[1] == "serve":
            kwargs["stdout"].write(SERVE_LINE)
            kwargs["stdout"].flush()
        return FakeProc(returncode=None)

    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", fake_popen)
    checker_calls = {"n": 0, "down": False}

    def checker(host, port, timeout):
        checker_calls["n"] += 1
        # Fail once, then ready -> exercise sleep path; later simulate a dead
        # endpoint so status() must stop claiming an encrypted tunnel.
        return not checker_calls["down"] and checker_calls["n"] > 1

    spec = TunnelSpec(
        address="", local_port=1234, allowed_peers=(NODEKEY,), psk_env="LOOP_TEST_PSK"
    )
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="test-psk", checker=checker)
    endpoint = tunnel.start()
    assert endpoint == "127.0.0.1:1234"
    assert captured["command"] == ["/bin/tailcat", "forward", ADDRESS, "1234:9100"]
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
    assert status["allow_enforced_by"] == "tailcat-serve"
    assert status["address_fingerprint"] is not None
    checker_calls["down"] = True
    degraded = tunnel.status()
    assert degraded["ready"] is False
    assert degraded["e2e_encrypted"] is False
    tunnel.close()
    assert tunnel.mode == "closed"


def test_external_address_skips_serve(monkeypatch) -> None:
    commands: list[list[str]] = []
    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", _fake_popen_factory(commands))
    spec = TunnelSpec(address=ADDRESS, allowed_peers=(NODEKEY,), psk_env="LOOP_TEST_PSK")
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="psk", checker=lambda *a: True)
    tunnel.start()
    assert len(commands) == 1
    assert commands[0][1] == "forward"
    assert tunnel.status()["allow_enforced_by"] == "external-serve"
    tunnel.set_allowed_peers([NODEKEY.replace("a", "b")])
    assert len(commands) == 2
    assert tunnel.spec.address == ADDRESS
    tunnel.close()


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


def test_wait_for_address_early_exit_and_timeout(monkeypatch) -> None:
    monkeypatch.setattr("loop.tailcat.tunnel.tempfile.TemporaryFile", lambda *a, **k: FakeFile(b"serve failed"))
    spec = TunnelSpec(address="")
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="psk")
    tunnel._serve_file = FakeFile(b"serve failed")
    tunnel._serve_process = FakeProc(returncode=2)
    with pytest.raises(LoopError) as cap:
        tunnel._wait_for_address(lambda: "", 8.0)
    assert cap.value.code == TAILCAT_MISSING
    assert "serve failed" in cap.value.message

    tunnel._serve_process = FakeProc(returncode=None)
    outputs = iter(["", SERVE_LINE.decode()])
    monkeypatch.setattr("loop.tailcat.tunnel.time.sleep", lambda _: None)
    assert tunnel._wait_for_address(lambda: next(outputs), 8.0) == ADDRESS

    tunnel._serve_process = None
    calls = {"n": 0}

    def fake_time() -> float:
        calls["n"] += 1
        return 0 if calls["n"] == 1 else 1000

    monkeypatch.setattr("loop.tailcat.tunnel.time.time", fake_time)
    with pytest.raises(LoopError) as timeout:
        tunnel._wait_for_address(lambda: "", 8.0)
    assert timeout.value.code == TAILCAT_MISSING


def test_tailcat_psk_value_is_not_required(monkeypatch) -> None:
    monkeypatch.delenv("LOOP_TAILCAT_PSK", raising=False)
    commands: list[list[str]] = []
    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", _fake_popen_factory(commands))
    spec = TunnelSpec(address=ADDRESS, local_port=1234)
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", checker=lambda *a: True)
    tunnel.start()
    # Real tailcat carries the PSK inside its tc... address; no env value needed.
    assert commands == [["/bin/tailcat", "forward", ADDRESS, "1234:9100"]]
    tunnel.close()

    bad_env = TunnelSpec(address=ADDRESS, local_port=1234, psk_env="BAD-ENV")
    tunnel = TailcatTunnel(bad_env, binary_path="/bin/tailcat", checker=lambda *a: True)
    with pytest.raises(LoopError) as cap:
        tunnel.start()
    assert cap.value.code == CONFIG_INVALID


def test_stderr_tail() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, allow_insecure=False)
    tunnel._stderr_file = FakeFile(b"something went wrong")
    assert tunnel._stderr_tail() == "something went wrong"
    assert tunnel._stderr_tail(FakeFile(b"serve err")) == "serve err"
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


def test_health_tailcat_serve_exited() -> None:
    spec = TunnelSpec(address="tcX", local_port=1234)
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="test-psk")
    tunnel._mode = "tailcat"
    tunnel._process = FakeProc(returncode=None)
    tunnel._serve_process = FakeProc(returncode=1)
    tunnel._checker = lambda *a: True
    assert tunnel.health() is False


def test_start_maps_os_error_to_structured_loop_error(monkeypatch) -> None:
    def missing_binary(command, **kwargs):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", missing_binary)
    spec = TunnelSpec(address="", local_port=1234, allowed_peers=(NODEKEY,), psk_env="LOOP_TEST_PSK")
    tunnel = TailcatTunnel(
        spec, binary_path="/missing/tailcat", psk_value="psk", checker=lambda *a: True
    )
    with pytest.raises(LoopError) as captured:
        tunnel.start()
    assert captured.value.code == TAILCAT_MISSING
    assert captured.value.http_status == 503
    assert "/missing/tailcat" in captured.value.message


def test_set_allowed_peers_os_error_records_repo_code_and_self_heals(monkeypatch) -> None:
    commands: list[list[str]] = []
    broken = [False]

    def popen(command, **kwargs):
        if broken[0]:
            raise FileNotFoundError(2, "No such file or directory")
        return _fake_popen_factory(commands)(command, **kwargs)

    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", popen)
    spec = TunnelSpec(
        address="", local_port=1234, allowed_peers=(NODEKEY,), psk_env="LOOP_TEST_PSK"
    )
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="psk", checker=lambda *a: True)
    tunnel.start()
    broken[0] = True
    with pytest.raises(LoopError) as captured:
        tunnel.set_allowed_peers([NODEKEY.replace("a", "b")])
    assert captured.value.code == TAILCAT_MISSING
    assert tunnel.mode == "closed"
    assert tunnel.status()["rebuild_error"] == "TAILCAT_MISSING"
    assert tunnel.spec.allowed_peers == (NODEKEY,)

    # Restoring the binary is enough: the next policy change retries the rebuild.
    broken[0] = False
    replacement = NODEKEY.replace("a", "c")
    tunnel.set_allowed_peers([replacement])
    assert tunnel.mode == "tailcat"
    assert tunnel.status()["ready"] is True
    assert tunnel.status()["rebuild_error"] is None
    assert tunnel.spec.allowed_peers == (replacement,)
    assert f"--allow={replacement}" in commands[-2]
    tunnel.close()


def test_rebuild_error_code_normalises_os_error() -> None:
    assert TailcatTunnel._rebuild_error_code(FileNotFoundError(2, "missing")) == TAILCAT_MISSING


def test_pid_file_records_and_clears_only_this_stack(monkeypatch, tmp_path) -> None:
    class ProcWithPid(FakeProc):
        def __init__(self, pid: int) -> None:
            super().__init__(returncode=None)
            self.pid = pid

    pids = iter([111, 222])

    def popen(command, **kwargs):
        if command[1] == "serve":
            kwargs["stdout"].write(SERVE_LINE)
            kwargs["stdout"].flush()
        return ProcWithPid(next(pids))

    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", popen)
    proc = tmp_path / "proc"
    (proc / "111").mkdir(parents=True)
    fields = [str(index) for index in range(1, 53)]
    fields[21] = "4242"  # /proc/<pid>/stat field 22: starttime
    stat = f"111 (tailcat) S {' '.join(fields[3:])}"
    after_comm = stat.rsplit(") ", 1)[1].split()
    # comm is field 2, so state is token 0 and starttime (field 22) is token 19.
    assert after_comm[:2] == ["S", "4"]
    assert after_comm[18] == "21"  # field 21: itrealvalue
    assert after_comm[19] == "4242"  # field 22: starttime
    assert after_comm[20] == "23"  # field 23: cstime
    (proc / "111" / "stat").write_text(stat, encoding="ascii")
    monkeypatch.setattr("loop.tailcat.tunnel._PROC_ROOT", str(proc))
    pid_file = tmp_path / "tailcat.pid"
    spec = TunnelSpec(
        address="", local_port=1234, allowed_peers=(NODEKEY,), psk_env="LOOP_TEST_PSK"
    )
    tunnel = TailcatTunnel(
        spec, binary_path="/bin/tailcat", psk_value="psk", checker=lambda *a: True,
        pid_file=str(pid_file),
    )
    tunnel.start()
    # One PID with a kernel start token, one legacy pid-only line (no /proc entry).
    assert pid_file.read_text().splitlines() == ["111:4242", "222"]
    assert oct(pid_file.stat().st_mode & 0o777) == "0o600"
    tunnel.close()
    assert not pid_file.exists()


def test_pid_file_skips_popen_fakes_without_pid(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        "loop.tailcat.tunnel.subprocess.Popen", _fake_popen_factory([])
    )
    pid_file = tmp_path / "tailcat.pid"
    spec = TunnelSpec(
        address="", local_port=1234, allowed_peers=(NODEKEY,), psk_env="LOOP_TEST_PSK"
    )
    tunnel = TailcatTunnel(
        spec, binary_path="/bin/tailcat", psk_value="psk", checker=lambda *a: True,
        pid_file=str(pid_file),
    )
    tunnel.start()
    assert not pid_file.exists()
    tunnel.close()


def test_set_allowed_peers_unexpected_error_uses_repository_code(monkeypatch) -> None:
    commands: list[list[str]] = []
    calls = [0]

    def popen(command, **kwargs):
        calls[0] += 1
        if calls[0] == 3:
            raise ValueError("unexpected rebuild failure")
        return _fake_popen_factory(commands)(command, **kwargs)

    monkeypatch.setattr("loop.tailcat.tunnel.subprocess.Popen", popen)
    spec = TunnelSpec(
        address="", local_port=1234, allowed_peers=(NODEKEY,), psk_env="LOOP_TEST_PSK"
    )
    tunnel = TailcatTunnel(spec, binary_path="/bin/tailcat", psk_value="psk", checker=lambda *a: True)
    tunnel.start()
    with pytest.raises(ValueError):
        tunnel.set_allowed_peers([NODEKEY.replace("a", "b")])
    assert tunnel.status()["rebuild_error"] == INTERNAL_ERROR
    assert tunnel.spec.allowed_peers == (NODEKEY,)
    tunnel.close()
