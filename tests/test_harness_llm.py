"""Tests for the LLM provider SPI and its offline default."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from loop.errors import CONFIG_INVALID, EGRESS_DENIED, HARNESS_LLM_UNAVAILABLE, LoopError
from loop.harness.llm import (
    LLMRequest,
    MockProvider,
    OpenAICompatibleProvider,
    build_provider,
)


class FakeResponse:
    def __init__(self, status: int = 200, payload: Any = None, broken: bool = False) -> None:
        self.status_code = status
        self._payload = payload
        self._broken = broken

    def json(self) -> Any:
        if self._broken:
            raise ValueError("bad json")
        return self._payload


class FakeClient:
    def __init__(self, response: FakeResponse | None = None, error: Exception | None = None) -> None:
        self.response = response or FakeResponse()
        self.error = error
        self.calls: list[dict[str, Any]] = []
        self.closed = False

    async def post(self, url: str, content: str, headers: dict[str, str]) -> FakeResponse:
        self.calls.append({"url": url, "content": content, "headers": headers})
        if self.error is not None:
            raise self.error
        return self.response

    async def aclose(self) -> None:
        self.closed = True


def _payload(text: str = "answer") -> dict[str, Any]:
    return {"choices": [{"message": {"content": text}}]}


@pytest.mark.asyncio
async def test_mock_provider_is_deterministic() -> None:
    provider = MockProvider()
    request = LLMRequest(
        role="propose",
        system="s",
        prompt="p",
        context={"component": "memory", "content": "mem\n", "marker": "RULE"},
    )
    first = await provider.complete(request)
    second = await provider.complete(request)
    assert first == second
    assert json.loads(first.text)["patches"][0]["component"] == "memory"

    composed = await provider.complete(
        LLMRequest("compose", "s", "p", {"patches": [{"component": "memory", "content": "x"}]})
    )
    assert len(json.loads(composed.text)["patches"]) == 1
    assert (await provider.complete(LLMRequest("reflect", "s", "p", {"summary": "lesson"}))).text == "lesson"
    assert (await provider.complete(LLMRequest("other", "s", "p", {"answer": "a"}))).text == "a"
    assert (await provider.complete(LLMRequest("other", "s", "p"))).text == ""


def test_openai_provider_host_and_key_guards() -> None:
    with pytest.raises(LoopError) as exc:
        OpenAICompatibleProvider(base_url="", api_key="k", model="m", allowed_hosts=frozenset({"api.ok"}))
    assert exc.value.code == EGRESS_DENIED
    with pytest.raises(LoopError) as exc:
        OpenAICompatibleProvider(
            base_url="https://evil.example", api_key="k", model="m", allowed_hosts=frozenset({"api.ok"})
        )
    assert exc.value.code == EGRESS_DENIED
    with pytest.raises(LoopError) as exc:
        OpenAICompatibleProvider(
            base_url="https://api.ok", api_key="", model="m", allowed_hosts=frozenset({"api.ok"})
        )
    assert exc.value.code == HARNESS_LLM_UNAVAILABLE


@pytest.mark.asyncio
async def test_openai_provider_success() -> None:
    client = FakeClient(FakeResponse(payload=_payload("hello")))
    provider = OpenAICompatibleProvider(
        base_url="https://api.ok/v1/",
        api_key="secret",
        model="m",
        allowed_hosts=frozenset({"api.ok"}),
        http_client=client,  # type: ignore[arg-type]
    )
    result = await provider.complete(LLMRequest("other", "sys", "user", {"k": "v"}))
    assert result.text == "hello"
    assert result.model == "m"
    call = client.calls[0]
    assert call["url"] == "https://api.ok/v1/chat/completions"
    assert json.loads(call["content"])["model"] == "m"
    assert call["headers"]["Authorization"] == "Bearer secret"
    assert client.closed is False


@pytest.mark.asyncio
async def test_openai_provider_owns_client(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient(FakeResponse(payload=_payload("ok")))
    monkeypatch.setattr("loop.harness.llm.httpx.AsyncClient", lambda **_: client)
    provider = OpenAICompatibleProvider(
        base_url="https://api.ok", api_key="k", model="m", allowed_hosts=frozenset({"api.ok"})
    )
    assert (await provider.complete(LLMRequest("other", "s", "p"))).text == "ok"
    assert client.closed is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response,error",
    [
        (FakeResponse(), httpx.ConnectError("down")),
        (FakeResponse(status=503), None),
        (FakeResponse(broken=True), None),
        (FakeResponse(payload={}), None),
        (FakeResponse(payload={"choices": []}), None),
        (FakeResponse(payload={"choices": "bad"}), None),
        (FakeResponse(payload=_payload("")), None),
    ],
)
async def test_openai_provider_failure_paths(response: FakeResponse, error: Exception | None) -> None:
    client = FakeClient(response, error)
    provider = OpenAICompatibleProvider(
        base_url="https://api.ok",
        api_key="k",
        model="m",
        allowed_hosts=frozenset({"api.ok"}),
        http_client=client,  # type: ignore[arg-type]
    )
    with pytest.raises(LoopError) as exc:
        await provider.complete(LLMRequest("other", "s", "p"))
    assert exc.value.code == HARNESS_LLM_UNAVAILABLE
    assert "ConnectError" not in exc.value.message
    if error is not None:
        assert "network error" in exc.value.message


def test_build_provider() -> None:
    assert isinstance(build_provider(provider="mock"), MockProvider)
    assert isinstance(
        build_provider(provider="openai", base_url="https://api.ok", api_key="k", model="m", allowed_hosts=frozenset({"api.ok"})),
        OpenAICompatibleProvider,
    )
    with pytest.raises(LoopError) as exc:
        build_provider(provider="openai")
    assert exc.value.code == CONFIG_INVALID
    with pytest.raises(LoopError) as exc:
        build_provider(provider="wat")
    assert exc.value.code == CONFIG_INVALID
