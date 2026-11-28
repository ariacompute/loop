"""Reusable external-system adapter framework.

The framework owns four adapter kinds (compute / monitor / ticket / notify),
an outbound host allowlist, a redacting HTTP client with an injectable
transport and a deterministic offline fallback. Domain semantics stay in the
plugin layer; this module never reads user tokens and never opens a socket on
the default (unconfigured) path.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..errors import (
    ADAPTER_CONFIG_INVALID,
    ADAPTER_UNAVAILABLE,
    ADAPTER_UNKNOWN,
    EGRESS_DENIED,
    LoopError,
)

ADAPTER_KINDS: tuple[str, ...] = ("compute", "monitor", "ticket", "notify")


def mock_payload(kind: str, intent: str) -> dict[str, object]:
    """Deterministic offline response; never reads env values or opens sockets."""
    if kind not in ADAPTER_KINDS:
        return {"ok": False, "reason_code": ADAPTER_UNKNOWN}
    return {"ok": True, "kind": kind, "echo": intent[:120], "provider": "mock"}


class AdapterHub:
    """Dispatch external-system calls with egress control and redacted errors."""

    def __init__(
        self,
        *,
        egress_allowed_hosts: Any = (),
        timeout: float = 5.0,
        transport: Any = None,
        specs: Mapping[str, tuple[str, str]] | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.egress_allowed_hosts = frozenset(
            host.strip().lower() for host in egress_allowed_hosts if str(host).strip()
        )
        self.timeout = timeout
        self._transport = transport
        self._specs: dict[str, tuple[str, str]] = {
            kind: (spec[0], spec[1] if len(spec) > 1 else "") for kind, spec in (specs or {}).items()
        }
        self._env: Mapping[str, str] = env if env is not None else os.environ

    def register(self, kind: str, url_env: str, token_env: str = "") -> None:
        """Map an adapter kind to the env names holding its URL and Bearer."""
        if kind not in ADAPTER_KINDS:
            raise LoopError(ADAPTER_CONFIG_INVALID, "unknown adapter kind")
        self._specs[kind] = (url_env, token_env)

    def dispatch(self, kind: str, intent: str) -> dict[str, object]:
        if kind not in ADAPTER_KINDS:
            raise LoopError(ADAPTER_CONFIG_INVALID, "unknown adapter kind")
        spec = self._specs.get(kind)
        if spec is None:
            return mock_payload(kind, intent)
        url_env, token_env = spec
        url = (self._env.get(url_env) or "").strip()
        if not url:
            return mock_payload(kind, intent)
        if self._host(url) not in self.egress_allowed_hosts:
            raise LoopError(EGRESS_DENIED, "adapter host is not in the egress allowlist")
        headers = {"Content-Type": "application/json"}
        if token_env:
            token = (self._env.get(token_env) or "").strip()
            if not token:
                raise LoopError(ADAPTER_CONFIG_INVALID, "adapter token env var is empty")
            headers["Authorization"] = f"Bearer {token}"
        client = httpx.Client(base_url=url, timeout=self.timeout, transport=self._transport)
        try:
            response = client.post(
                "/", json={"kind": kind, "intent": intent[:120]}, headers=headers
            )
        except httpx.TimeoutException as exc:
            raise LoopError(ADAPTER_UNAVAILABLE, "adapter request timed out") from exc
        except httpx.HTTPError as exc:
            raise LoopError(ADAPTER_UNAVAILABLE, "adapter request failed") from exc
        finally:
            client.close()
        if response.status_code >= 400:
            raise LoopError(ADAPTER_UNAVAILABLE, "adapter request rejected")
        try:
            data = response.json()
        except ValueError as exc:
            raise LoopError(ADAPTER_UNAVAILABLE, "adapter returned invalid json") from exc
        if not isinstance(data, dict):
            raise LoopError(ADAPTER_UNAVAILABLE, "adapter returned invalid json")
        return {"ok": True, "kind": kind, "provider": "http", "echo": intent[:120], "data": data}

    def _host(self, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise LoopError(ADAPTER_CONFIG_INVALID, "adapter URL must be an absolute http(s) URL")
        if parts.username or parts.password:
            raise LoopError(ADAPTER_CONFIG_INVALID, "adapter URL must not embed credentials")
        return parts.hostname.lower()
