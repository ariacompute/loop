"""tailcat tunnel process wrapper.

- Normal mode: invoke the real tailcat binary to forward a local port to the peer (E2E encrypted).
- Offline fallback: when LOOP_ALLOW_INSECURE_TUNNEL=1, use an in-process loopback TCP proxy,
  explicitly marked as "no WireGuard E2E", for local demo and tests only.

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
from dataclasses import dataclass
from typing import Callable

from ..errors import CONFIG_INVALID, TAILCAT_MISSING, LoopError

log = logging.getLogger(__name__)

DEFAULT_FORWARD_TEMPLATE = "{bin} forward {port} {addr}"
# A WireGuard nodekey is `nodekey:<64 hex>` (colon included); the legacy short
# peer name remains valid for local demos and the allow-list file.
PEER_KEY_PATTERN = re.compile(
    r"^(?:nodekey:[0-9A-Fa-f]{64}|(?!-)[A-Za-z0-9._~+/=-]{4,256})$"
)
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


@dataclass
class TunnelSpec:
    address: str
    allowed_peers: tuple[str, ...] = ()
    psk_env: str = "LOOP_TAILCAT_PSK"
    local_port: int = 9200
    upstream_host: str = "127.0.0.1"
    upstream_port: int = 9100


def port_open(host: str, port: int, timeout: float = 0.3) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def build_forward_command(
    binary: str, spec: TunnelSpec, template: str | None = None
) -> list[str]:
    raw = template or os.environ.get("LOOP_TAILCAT_FORWARD_ARGS") or DEFAULT_FORWARD_TEMPLATE
    command = shlex.split(
        raw.format(
            bin=binary,
            addr=spec.address,
            port=spec.local_port,
            upstream=f"{spec.upstream_host}:{spec.upstream_port}",
        )
    )
    for peer in spec.allowed_peers:
        if not isinstance(peer, str) or not PEER_KEY_PATTERN.fullmatch(peer):
            raise LoopError(CONFIG_INVALID, "Allowed peer key contains unsafe characters", 400)
        # NOTE: on the real tailcat CLI `--allow` belongs to the upstream `serve`
        # process; on this client `forward` invocation it is a local simulation
        # of that policy. The actual network gate is mcp.guard's peer check.
        command.extend(("--allow", peer))
    return command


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
        checker: Callable[[str, int, float], bool] = port_open,
    ) -> None:
        self.spec = spec
        self._binary = binary_path
        self._allow_insecure = allow_insecure
        self._command_template = command_template
        self._psk_value = psk_value
        self._checker = checker
        self._process: subprocess.Popen[bytes] | None = None
        self._stderr_file = None
        self._server: _ProxyServer | None = None
        self._thread: threading.Thread | None = None
        self._mode = "pending"

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def local_endpoint(self) -> str:
        return f"127.0.0.1:{self.spec.local_port}"

    def start(self) -> str:
        if self._binary:
            self._start_tailcat()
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
        return self.local_endpoint

    def _start_tailcat(self) -> None:
        assert self._binary is not None
        if (
            not ENV_NAME_PATTERN.fullmatch(self.spec.psk_env)
            or self.spec.psk_env in RESERVED_ENV_KEYS
        ):
            raise LoopError(CONFIG_INVALID, "PSK environment variable name is invalid", 503)
        psk = self._psk_value or os.environ.get(self.spec.psk_env, "")
        if not psk:
            raise LoopError(
                CONFIG_INVALID,
                f"Missing PSK value in environment variable {self.spec.psk_env}",
                503,
            )
        command = build_forward_command(self._binary, self.spec, self._command_template)
        env = {key: os.environ[key] for key in CHILD_ENV_KEYS if key in os.environ}
        env[self.spec.psk_env] = psk
        self._stderr_file = tempfile.TemporaryFile()
        self._process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=self._stderr_file,
            env=env,
        )
        self._mode = "tailcat"
        log.info("Started tailcat tunnel: local %s -> peer (bin=%s)", self.local_endpoint, self._binary)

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

    def _stderr_tail(self, limit: int = 300) -> str:
        if self._stderr_file is None:
            return ""
        try:
            self._stderr_file.seek(0)
            text = self._stderr_file.read().decode("utf-8", errors="replace")
        except OSError:
            return ""
        return text.strip()[-limit:]

    def health(self) -> bool:
        if self._mode == "tailcat" and self._process is not None:
            if self._process.poll() is not None:
                return False
        if self._mode == "insecure-loopback" and self._server is None:
            return False
        if self._mode == "pending":
            return False
        return self._checker("127.0.0.1", self.spec.local_port, 0.2)

    def status(self) -> dict[str, object]:
        return {
            "mode": self._mode,
            "ready": self.health(),
            "local_endpoint": self.local_endpoint,
            "allowed_peers": len(self.spec.allowed_peers),
            "e2e_encrypted": self._mode == "tailcat",
        }

    def set_allowed_peers(self, peers: list[str]) -> None:
        """Converge the peer policy; a running tailcat process must rebuild its argv."""
        self.spec.allowed_peers = tuple(peers)
        if self._mode == "tailcat":
            self.close()
            self.start()

    def close(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=3)
            except subprocess.TimeoutExpired:  # pragma: no cover
                self._process.kill()
        self._process = None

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
        self._mode = "closed"

    def __enter__(self) -> "TailcatTunnel":
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
