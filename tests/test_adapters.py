"""External system adapters: egress control, redaction, mock fallback, no sockets."""

from __future__ import annotations

import httpx
import pytest

from loop.components.adapters import (
    ADAPTER_KINDS,
    AdapterHub,
    mock_payload,
)
from loop.errors import ADAPTER_CONFIG_INVALID, ADAPTER_UNAVAILABLE, EGRESS_DENIED, LoopError
from loop.verticals.integrations import adapters as pack_adapters

ENV = {
    "LOOP_INT_MONITOR_URL": "https://monitor.example.com/v1",
    "LOOP_INT_MONITOR_TOKEN": "secret-monitor-token",
    "LOOP_INT_TICKET_URL": "https://tickets.example.com/api",
    "LOOP_INT_TICKET_TOKEN": "secret-ticket-token",
    "LOOP_INT_COMPUTE_URL": "https://compute.example.com/api",
    "LOOP_INT_COMPUTE_TOKEN": "secret-compute-token",
    "LOOP_INT_NOTIFY_URL": "https://notify.example.com/hook",
    "LOOP_INT_NOTIFY_TOKEN": "secret-notify-token",
}
HOSTS = frozenset(
    {
        "monitor.example.com",
        "tickets.example.com",
        "compute.example.com",
        "notify.example.com",
    }
)


def _hub(handler=None, *, env=None, hosts=HOSTS, specs=None, timeout=5.0):
    return AdapterHub(
        egress_allowed_hosts=hosts,
        timeout=timeout,
        transport=httpx.MockTransport(handler) if handler is not None else None,
        specs=specs or {kind: (pack_adapters.URL_ENV[kind], pack_adapters.TOKEN_ENV[kind]) for kind in ADAPTER_KINDS},
        env=env if env is not None else ENV,
    )


def test_kinds_and_mock_payload():
    assert ADAPTER_KINDS == ("compute", "monitor", "ticket", "notify")
    for kind in ADAPTER_KINDS:
        result = mock_payload(kind, "hello")
        assert result["ok"] is True and result["provider"] == "mock" and result["kind"] == kind
    assert mock_payload("unknown", "x")["ok"] is False


def test_mock_fallback_opens_no_socket():
    hub = _hub(lambda request: pytest.fail("transport must not be used"), env={})
    for kind in ADAPTER_KINDS:
        assert hub.dispatch(kind, "query")["provider"] == "mock"


def test_unknown_kind_is_config_error():
    with pytest.raises(LoopError) as captured:
        _hub().dispatch("unknown", "x")
    assert captured.value.code == ADAPTER_CONFIG_INVALID


def test_unconfigured_kind_uses_mock():
    hub = _hub(specs={"monitor": ("LOOP_INT_MONITOR_URL", "LOOP_INT_MONITOR_TOKEN")})
    assert hub.dispatch("compute", "x")["provider"] == "mock"


def test_register_and_invalid_register():
    hub = _hub(specs={})
    hub.register("monitor", "LOOP_INT_MONITOR_URL", "LOOP_INT_MONITOR_TOKEN")
    with pytest.raises(LoopError) as captured:
        hub.register("bogus", "A", "B")
    assert captured.value.code == ADAPTER_CONFIG_INVALID


@pytest.mark.parametrize("kind", ADAPTER_KINDS)
def test_all_kinds_success(kind):
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"kind": kind, "value": "ok"})

    result = _hub(handler).dispatch(kind, "check")
    assert result["ok"] is True and result["provider"] == "http" and result["data"]["value"] == "ok"
    assert seen["auth"] == f"Bearer {ENV[f'LOOP_INT_{kind.upper()}_TOKEN']}"
    assert str(kind) in str(seen["url"])


def test_no_token_header_when_no_token_env():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={})

    hub = _hub(handler, specs={"monitor": ("LOOP_INT_MONITOR_URL", "")})
    hub.dispatch("monitor", "x")
    assert seen["auth"] is None


def test_empty_token_env_value_fails_closed():
    with pytest.raises(LoopError) as captured:
        _hub(lambda r: httpx.Response(200, json={}), env={**ENV, "LOOP_INT_MONITOR_TOKEN": ""}).dispatch(
            "monitor", "x"
        )
    assert captured.value.code == ADAPTER_CONFIG_INVALID


def test_egress_host_not_allowed():
    hub = _hub(
        lambda r: pytest.fail("no request after egress denial"),
        env={**ENV, "LOOP_INT_MONITOR_URL": "https://evil.example.org/hook"},
    )
    with pytest.raises(LoopError) as captured:
        hub.dispatch("monitor", "x")
    assert captured.value.code == EGRESS_DENIED


@pytest.mark.parametrize(
    "url",
    ["monitor.example.com/path", "ftp://monitor.example.com/x", "https://u:p@monitor.example.com/x"],
)
def test_invalid_adapter_urls(url):
    hub = _hub(lambda r: httpx.Response(200, json={}), env={**ENV, "LOOP_INT_MONITOR_URL": url})
    with pytest.raises(LoopError) as captured:
        hub.dispatch("monitor", "x")
    assert captured.value.code == ADAPTER_CONFIG_INVALID


@pytest.mark.parametrize("status", [401, 404, 500])
def test_http_error_status_redacted(status):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="dsn=secret password=hunter2")

    with pytest.raises(LoopError) as captured:
        _hub(handler).dispatch("monitor", "x")
    assert captured.value.code == ADAPTER_UNAVAILABLE
    assert "secret" not in captured.value.message and "hunter2" not in captured.value.message


def test_timeout_redacted():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    with pytest.raises(LoopError) as captured:
        _hub(handler, timeout=0.01).dispatch("monitor", "x")
    assert captured.value.code == ADAPTER_UNAVAILABLE


def test_transport_error_redacted():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    with pytest.raises(LoopError) as captured:
        _hub(handler).dispatch("monitor", "x")
    assert captured.value.code == ADAPTER_UNAVAILABLE


def test_invalid_json_redacted():
    with pytest.raises(LoopError) as captured:
        _hub(lambda r: httpx.Response(200, text="not json")).dispatch("monitor", "x")
    assert captured.value.code == ADAPTER_UNAVAILABLE


def test_non_dict_json_redacted():
    with pytest.raises(LoopError) as captured:
        _hub(lambda r: httpx.Response(200, json=["a", "b"])).dispatch("monitor", "x")
    assert captured.value.code == ADAPTER_UNAVAILABLE


def test_intent_truncated():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={})

    result = _hub(handler).dispatch("monitor", "z" * 200)
    assert result["echo"] == "z" * 120
    assert seen["body"]["intent"] == "z" * 120


def test_build_hub_from_env_names():
    hub = pack_adapters.build_hub(
        egress_allowed_hosts=HOSTS,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True})),
        env=ENV,
    )
    assert hub.dispatch("compute", "x")["provider"] == "http"
    assert pack_adapters.build_hub(env={}).dispatch("ticket", "x")["provider"] == "mock"
