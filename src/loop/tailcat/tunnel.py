"""tailcat tunnel process wrapper.

- Real mode: run `tailcat serve --allow=<nodekeys>` locally, so the WireGuard
  handshake itself refuses unlisted clients; capture its out-of-band `tc...`
  address, then run `tailcat forward <addr> <local>:<remote>`.
- External mode: `LOOP_TC_ADDRESS` points at an already-running `serve`; its
  `--allow` policy is owned by that external process.
- Offline fallback: when LOOP_ALLOW_INSECURE_TUNNEL=1, use an in-process loopback TCP
  proxy, explicitly marked as "no WireGuard E2E", for local demo and tests only.

All CLI argument differences are confined to this file; the business layer does not build commands directly.
"""

from __future__ import annotations

import logging
import os
import re
import select
import shlex
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from ..errors import CONFIG_INVALID, INTERNAL_ERROR, TAILCAT_MISSING, LoopError
from .address import parse

log = logging.getLogger(__name__)

DEFAULT_FORWARD_TEMPLATE = "{bin} forward {addr} {port}:{upstream_port}"
DEFAULT_SERVE_TEMPLATE = "{bin} serve --allow={allow} --key=new {upstream_port}"
# `--allow` is enforced by `serve` and takes full WireGuard node keys, not the
# legacy short peer names used by the loopback demo.
NODEKEY_PATTERN = re.compile(r"^nodekey:[0-9A-Fa-f]{64}$")
ADDRESS_PATTERN = re.compile(r"tc[0-9A-Za-z_\-=+/]{10,}")
ENV_NAME_PATTERN = re.compile(r"^[A-Z_][A-Z0-9_]*$")
CHILD_ENV_KEYS = (
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "SSL_CERT_FILE",
    "TAILCAT_DERPMAP_URL",
)
RESERVED_ENV_KEYS = frozenset(CHILD_ENV_KEYS)
# Linux proc root; tests override this to exercise both token branches.
_PROC_ROOT = "/proc"


def _pid_start_token(pid: int) -> str:
    """Return the kernel starttime of ``pid`` so a recycled PID cannot be reused.

    Field 22 of /proc/<pid>/stat changes on every process start. The value is
    written next to the PID in the pid file and re-checked by ``make down``
    before any signal is sent. Absent /proc (non-Linux) or an unreadable stat
    falls back to the legacy pid-only format.
    """
    try:
        stat = Path(_PROC_ROOT, str(pid), "stat").read_text(encoding="ascii")
        return stat.rsplit(") ", 1)[1].split()[19]
    except (OSError, IndexError, UnicodeDecodeError):
        return ""


@dataclass
class TunnelSpec:
    address: str
    allowed_peers: tuple[str, ...] = ()
    psk_env: str = "LOOP_TAILCAT_PSK"
    local_port: int = 9200
    upstream_host: str = "127.0.0.1"
    upstream_port: int = 9100
    address_file: str = ""


def port_open(host: str, port: int, timeout: float = 0.3) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def find_address(output: str) -> str | None:
    """Pull the first valid `tc...` address out of `tailcat serve` output."""
    match = ADDRESS_PATTERN.search(output)
    return parse(match.group(0)).raw if match else None


def build_forward_command(
    binary: str, spec: TunnelSpec, template: str | None = None
) -> list[str]:
    raw = template or os.environ.get("LOOP_TAILCAT_FORWARD_ARGS") or DEFAULT_FORWARD_TEMPLATE
    return shlex.split(
        raw.format(
            bin=binary,
            addr=spec.address,
            port=spec.local_port,
            upstream=f"{spec.upstream_host}:{spec.upstream_port}",
            upstream_port=spec.upstream_port,
        )
    )


def build_serve_command(
    binary: str, spec: TunnelSpec, template: str | None = None
) -> list[str]:
    """Build the side that actually enforces `--allow` (one comma-separated flag)."""
    # tailcat's `--allow=none` means an empty allow set: fail-closed after the
    # last peer is removed, rather than restarting with an implicit open policy.
    if not spec.allowed_peers:
        allow = "none"
    else:
        allow = ",".join(spec.allowed_peers)
    for peer in spec.allowed_peers:
        if not NODEKEY_PATTERN.fullmatch(peer):
            raise LoopError(
                CONFIG_INVALID,
                "tailcat serve --allow requires nodekey:<64 hex>; run bash scripts/bootstrap.sh",
                503,
            )
    raw = template or os.environ.get("LOOP_TAILCAT_SERVE_ARGS") or DEFAULT_SERVE_TEMPLATE
    return shlex.split(
        raw.format(
            bin=binary,
            allow=allow,
            upstream_port=spec.upstream_port,
        )
    )


class _ProxyServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], upstream: tuple[str, int]) -> None:
        self.upstream = upstream
        super().__init__(address, _ProxyHandler)


class _ProxyHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:  # pragma: no cover - real socket behavior
        upstream = self.server.upstream  # type: ignore[attr-defined]
        try:
            remote = socket.create_connection(upstream, timeout=5)
        except OSError as exc:
            log.warning("Loopback proxy cannot connect to upstream %s: %s", upstream, exc)
            return
        try:
            peers = {self.request: remote, remote: self.request}
            while True:
                readable, _, errored = select.select(list(peers), [], list(peers), 300)
                if errored or not readable:
                    break
                for sock in readable:
                    chunk = sock.recv(65536)
                    if not chunk:
                        return
                    peers[sock].sendall(chunk)
        finally:
            remote.close()


class TailcatTunnel:
    def __init__(
        self,
        spec: TunnelSpec,
        *,
        binary_path: str | None = None,
        allow_insecure: bool = False,
        command_template: str | None = None,
        psk_value: str = "",
        serve_timeout: float = 30.0,
        checker: Callable[[str, int, float], bool] = port_open,
        pid_file: str | None = None,
    ) -> None:
        self.spec = spec
        self._binary = binary_path
        self._pid_file = pid_file
        self._allow_insecure = allow_insecure
        self._command_template = command_template
        self._psk_value = psk_value
        self._serve_timeout = serve_timeout
        self._checker = checker
        self._process: subprocess.Popen[bytes] | None = None
        self._serve_process: subprocess.Popen[bytes] | None = None
        self._stderr_file = None
        self._serve_file = None
        self._server: _ProxyServer | None = None
        self._thread: threading.Thread | None = None
        self._mode = "pending"
        self._external_serve = False
        self._last_rebuild_error: str | None = None
        self._rebuild_pending = False

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def local_endpoint(self) -> str:
        return f"127.0.0.1:{self.spec.local_port}"

    def start(self) -> str:
        if self._binary:
            try:
                self._start_tailcat()
            except OSError as exc:
                # A configured path is not a usable binary: missing file, noexec
                # mount and permission errors all surface here as raw OSError.
                raise LoopError(
                    TAILCAT_MISSING,
                    f"tailcat binary is unusable at {self._binary} (errno={exc.errno})",
                    503,
                ) from exc
        elif self._allow_insecure:
            self._start_loopback()
        else:
            raise LoopError(
                TAILCAT_MISSING,
                "Missing tailcat binary; run bash scripts/bootstrap.sh first, "
                "or set LOOP_ALLOW_INSECURE_TUNNEL=1 for local demo only",
                503,
            )
        self._wait_ready()
        self._rebuild_pending = False
        return self.local_endpoint

    def _start_tailcat(self) -> None:
        assert self._binary is not None
        if (
            not ENV_NAME_PATTERN.fullmatch(self.spec.psk_env)
            or self.spec.psk_env in RESERVED_ENV_KEYS
        ):
            raise LoopError(CONFIG_INVALID, "PSK environment variable name is invalid", 503)
        psk = self._psk_value or os.environ.get(self.spec.psk_env, "")
        env = {key: os.environ[key] for key in CHILD_ENV_KEYS if key in os.environ}
        if psk:
            # Legacy injection only: real tailcat derives the PSK from its own
            # address, so a missing value is no longer a startup precondition.
            env[self.spec.psk_env] = psk

        if self.spec.address:
            # An externally managed serve owns its own --allow policy.
            self._external_serve = True
        else:
            self._serve_file = tempfile.TemporaryFile()
            self._serve_process = subprocess.Popen(
                build_serve_command(self._binary, self.spec),
                stdout=self._serve_file,
                stderr=subprocess.STDOUT,
                env=env,
            )
            address = self._wait_for_address(self._read_serve_output, self._serve_timeout)
            self.spec.address = address
            self._publish_address(address)

        command = build_forward_command(self._binary, self.spec, self._command_template)
        self._stderr_file = tempfile.TemporaryFile()
        self._process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=self._stderr_file,
            env=env,
        )
        self._mode = "tailcat"
        self._write_pid_file()
        log.info(
            "Started tailcat tunnel: local %s -> peer (bin=%s, allow_enforced_by=%s)",
            self.local_endpoint,
            self._binary,
            "external-serve" if self._external_serve else "tailcat-serve",
        )

    def _write_pid_file(self) -> None:
        """Record only this stack's tailcat children; `make down` reads this file."""
        if not self._pid_file:
            return
        pids: list[str] = []
        for proc in (self._serve_process, self._process):
            pid = getattr(proc, "pid", None)
            if isinstance(pid, int):
                token = _pid_start_token(pid)
                pids.append(f"{pid}:{token}" if token else str(pid))
        if not pids:
            return
        target = Path(self._pid_file)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(pids) + "\n", encoding="utf-8")
        target.chmod(0o600)

    def _clear_pid_file(self) -> None:
        if self._pid_file:
            Path(self._pid_file).unlink(missing_ok=True)

    def _read_serve_output(self) -> str:
        assert self._serve_file is not None
        self._serve_file.seek(0)
        return self._serve_file.read().decode("utf-8", errors="replace")

    def _wait_for_address(
        self, reader: Callable[[], str], timeout: float
    ) -> str:
        deadline = time.time() + timeout
        while time.time() < deadline:
            found = find_address(reader())
            if found is not None:
                return found
            if self._serve_process is not None and self._serve_process.poll() is not None:
                raise LoopError(
                    TAILCAT_MISSING,
                    f"tailcat serve exited early (code={self._serve_process.returncode}): "
                    f"{self._stderr_tail(self._serve_file)}",
                    503,
                )
            time.sleep(0.05)
        raise LoopError(
            TAILCAT_MISSING,
            f"tailcat serve did not publish a tc... address within {timeout:.0f}s",
            503,
        )

    def _publish_address(self, address: str) -> None:
        if not self.spec.address_file:
            return
        target = Path(self.spec.address_file)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(address + "\n", encoding="utf-8")
        target.chmod(0o600)
        log.info("Published tailcat address out of band to %s (%s)", target, parse(address).redacted())

    def _start_loopback(self) -> None:
        upstream = (self.spec.upstream_host, self.spec.upstream_port)
        self._server = _ProxyServer(("127.0.0.1", self.spec.local_port), upstream)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        self._mode = "insecure-loopback"
        log.warning(
            "Insecure loopback proxy enabled (no WireGuard E2E): local %s -> %s. Local demo only.",
            self.local_endpoint,
            f"{upstream[0]}:{upstream[1]}",
        )

    def _wait_ready(self, timeout: float = 8.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._process is not None and self._process.poll() is not None:
                raise LoopError(
                    TAILCAT_MISSING,
                    f"tailcat process exited early (code={self._process.returncode}): {self._stderr_tail()}",
                    503,
                )
            if self._checker("127.0.0.1", self.spec.local_port, 0.2):
                return
            time.sleep(0.15)
        raise LoopError(
            TAILCAT_MISSING,
            f"Tunnel port {self.local_endpoint} was not ready within {timeout:.0f}s: {self._stderr_tail()}",
            503,
        )

    def _stderr_tail(self, handle=None, limit: int = 300) -> str:
        if handle is None:
            handle = self._stderr_file
        if handle is None:
            return ""
        try:
            handle.seek(0)
            text = handle.read().decode("utf-8", errors="replace")
        except OSError:
            return ""
        return text.strip()[-limit:]

    def health(self) -> bool:
        if self._mode == "tailcat":
            for process in (self._process, self._serve_process):
                if process is not None and process.poll() is not None:
                    return False
        if self._mode == "insecure-loopback" and self._server is None:
            return False
        if self._mode == "pending":
            return False
        return self._checker("127.0.0.1", self.spec.local_port, 0.2)

    def _address_fingerprint(self) -> str | None:
        try:
            return parse(self.spec.address).fingerprint
        except LoopError:
            return None

    def status(self) -> dict[str, object]:
        if self._mode == "tailcat":
            allow_enforced_by = "external-serve" if self._external_serve else "tailcat-serve"
        else:
            allow_enforced_by = "mcp.guard"
        ready = self.health()
        return {
            "mode": self._mode,
            "ready": ready,
            "local_endpoint": self.local_endpoint,
            "allowed_peers": len(self.spec.allowed_peers),
            # An unready tunnel cannot enforce a WireGuard handshake; never claim
            # encryption when the local endpoint is down (e.g. orphaned serve,
            # port conflict during restart).
            "e2e_encrypted": self._mode == "tailcat" and ready,
            "allow_enforced_by": allow_enforced_by,
            "address_fingerprint": self._address_fingerprint(),
            "rebuild_error": self._last_rebuild_error,
        }

    @staticmethod
    def _rebuild_error_code(exc: Exception) -> str:
        """Expose only repository error codes, never Python exception class names."""
        if isinstance(exc, LoopError):
            return exc.code
        if isinstance(exc, OSError):
            return TAILCAT_MISSING
        return INTERNAL_ERROR

    def set_allowed_peers(self, peers: list[str]) -> None:
        """Converge the peer policy; a running tailcat process must rebuild its argv."""
        previous_peers = self.spec.allowed_peers
        previous_address = self.spec.address
        candidate = replace(self.spec, allowed_peers=tuple(peers))
        # A failed rebuild leaves the tunnel closed. Remember that intent so the
        # next policy change retries instead of silently accepting a dead tunnel.
        needs_rebuild = self._mode == "tailcat" or self._rebuild_pending
        if needs_rebuild:
            # Validate the new argv *before* stopping the running serve: a bad
            # nodekey must not take the network layer down.
            build_serve_command(self._binary or "", candidate, self._command_template)
        self.spec.allowed_peers = candidate.allowed_peers
        if needs_rebuild:
            if not self._external_serve:
                # A self-managed serve must publish a fresh address for the new policy.
                self.spec.address = ""
            try:
                self.close()
                self.start()
            except Exception as exc:
                self._last_rebuild_error = self._rebuild_error_code(exc)
                self._rebuild_pending = True
                self.spec.allowed_peers = previous_peers
                # A self-managed serve must be started afresh with the old policy;
                # reusing the old address would skip `serve` and forward to a dead peer.
                self.spec.address = previous_address if self._external_serve else ""
                try:
                    self.close()
                    self.start()
                except Exception:
                    # The original failure is the actionable one; do not mask it.
                    log.warning("tailcat rollback restart failed; keeping original rebuild error")
                raise
            self._last_rebuild_error = None

    def close(self) -> None:
        for process in (self._process, self._serve_process):
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:  # pragma: no cover
                    process.kill()
        self._process = None
        self._serve_process = None

        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        if self._stderr_file is not None:
            self._stderr_file.close()
            self._stderr_file = None
        if self._serve_file is not None:
            self._serve_file.close()
            self._serve_file = None
        self._clear_pid_file()
        self._mode = "closed"

    def __enter__(self) -> "TailcatTunnel":
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
