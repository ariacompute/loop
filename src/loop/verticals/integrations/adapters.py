"""External system adapters for the sample plugin pack.

The four kinds map to env-var names in the shipped manifest. With no URL
configured the hub returns a deterministic mock and opens no socket; with a URL
configured the reusable component validates the egress host before any request.
"""

from __future__ import annotations

from typing import Any

from ...components.adapters import ADAPTER_KINDS, AdapterHub, mock_payload

KINDS: tuple[str, ...] = ADAPTER_KINDS

# kind -> (URL env name, Bearer env name). Values are read from env at dispatch time.
TOKEN_ENV: dict[str, str] = {
    "compute": "LOOP_INT_COMPUTE_TOKEN",
    "monitor": "LOOP_INT_MONITOR_TOKEN",
    "ticket": "LOOP_INT_TICKET_TOKEN",
    "notify": "LOOP_INT_NOTIFY_TOKEN",
}
URL_ENV: dict[str, str] = {
    "compute": "LOOP_INT_COMPUTE_URL",
    "monitor": "LOOP_INT_MONITOR_URL",
    "ticket": "LOOP_INT_TICKET_URL",
    "notify": "LOOP_INT_NOTIFY_URL",
}


def build_hub(
    *,
    egress_allowed_hosts: Any = (),
    timeout: float = 5.0,
    transport: Any = None,
    env: Any = None,
) -> AdapterHub:
    """Build the plugin adapter hub; specs come only from env-var names."""
    specs = {kind: (URL_ENV[kind], TOKEN_ENV[kind]) for kind in KINDS}
    return AdapterHub(
        egress_allowed_hosts=egress_allowed_hosts,
        timeout=timeout,
        transport=transport,
        specs=specs,
        env=env,
    )


__all__ = ["KINDS", "TOKEN_ENV", "URL_ENV", "AdapterHub", "build_hub", "mock_payload"]
