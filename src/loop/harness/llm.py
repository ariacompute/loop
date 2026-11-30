"""LLM provider SPI with an offline-default deterministic implementation.

The real adapter is OpenAI-compatible and opt-in. Credentials are supplied as
values read from an environment variable name held by ``Settings``; neither the
key nor its plaintext is logged or stored in a harness file.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlparse

import httpx

from ..errors import (
    CONFIG_INVALID,
    EGRESS_DENIED,
    HARNESS_LLM_UNAVAILABLE,
    LoopError,
    safe_exception_detail,
)

PROVIDER_MOCK = "mock"
PROVIDER_OPENAI = "openai"
PROVIDERS = (PROVIDER_MOCK, PROVIDER_OPENAI)


@dataclass(frozen=True)
class LLMRequest:
    """One model call. ``context`` is used by the mock and serialized in the real prompt."""

    role: str
    system: str
    prompt: str
    context: Mapping[str, Any] = field(default_factory=dict)
    max_tokens: int = 2000
    temperature: float = 0.0


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str = "mock"


@runtime_checkable
class LLMProvider(Protocol):
    async def complete(self, request: LLMRequest) -> LLMResponse: ...


class MockProvider:
    """Deterministic offline provider; ``context`` carries the synthetic answer."""

    def __init__(self, *, model: str = "mock") -> None:
        self.model = model

    async def complete(self, request: LLMRequest) -> LLMResponse:
        context = request.context
        role = request.role
        if role == "propose":
            component = str(context.get("component", "systemprompt"))
            content = str(context.get("content", ""))
            marker = str(context.get("marker", ""))
            patches = [{"component": component, "content": f"{content}\n{marker}\n", "reason": f"evidence:{role}"}]
            text = json.dumps({"patches": patches}, ensure_ascii=False)
        elif role == "compose":
            raw = context.get("patches", ())
            patches = [dict(item) for item in raw if isinstance(item, dict)]
            text = json.dumps({"patches": patches}, ensure_ascii=False)
        elif role == "reflect":
            text = str(context.get("summary", "No evidence-backed lesson."))
        else:
            text = str(context.get("answer", ""))
        return LLMResponse(text=text, model=self.model)


class OpenAICompatibleProvider:
    """Minimal chat-completions adapter over the existing ``httpx`` dependency."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        allowed_hosts: frozenset[str] = frozenset(),
        timeout: float = 10.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        host = (urlparse(base_url).hostname or "").lower()
        if not host or host not in allowed_hosts:
            raise LoopError(EGRESS_DENIED, "LLM endpoint host is not allow-listed", 403, {"host": host})
        if not api_key:
            raise LoopError(HARNESS_LLM_UNAVAILABLE, "LLM credential is empty")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self._timeout = timeout
        self._http = http_client

    async def complete(self, request: LLMRequest) -> LLMResponse:
        payload = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": request.system},
                    {
                        "role": "user",
                        "content": f"{request.prompt}\n\nCONTEXT:\n{json.dumps(dict(request.context), ensure_ascii=False)}",
                    },
                ],
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
            },
            ensure_ascii=False,
        )
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        owns_client = self._http is None
        client = self._http or httpx.AsyncClient(timeout=self._timeout)
        try:
            response = await client.post(f"{self.base_url}/chat/completions", content=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise LoopError(
                HARNESS_LLM_UNAVAILABLE,
                f"LLM request failed: {safe_exception_detail(exc, 'network error')}",
            ) from exc
        finally:
            if owns_client:
                await client.aclose()
        if response.status_code != 200:
            raise LoopError(
                HARNESS_LLM_UNAVAILABLE,
                "LLM endpoint returned a non-success status",
                502,
                {"status": response.status_code},
            )
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LoopError(HARNESS_LLM_UNAVAILABLE, "LLM response has no usable completion") from exc
        if not isinstance(text, str) or not text:
            raise LoopError(HARNESS_LLM_UNAVAILABLE, "LLM completion is empty")
        return LLMResponse(text=text, model=self.model)


def build_provider(
    *,
    provider: str,
    model: str = "",
    base_url: str = "",
    api_key: str = "",
    allowed_hosts: frozenset[str] = frozenset(),
    timeout: float = 10.0,
    http_client: httpx.AsyncClient | None = None,
) -> LLMProvider:
    """Construct the configured provider; unknown values fail closed."""
    name = provider.strip().lower()
    if name == PROVIDER_MOCK:
        return MockProvider(model=model or "mock")
    if name == PROVIDER_OPENAI:
        if not base_url or not model:
            raise LoopError(CONFIG_INVALID, "OpenAI-compatible provider requires base URL and model")
        return OpenAICompatibleProvider(
            base_url=base_url,
            api_key=api_key,
            model=model,
            allowed_hosts=allowed_hosts,
            timeout=timeout,
            http_client=http_client,
        )
    raise LoopError(CONFIG_INVALID, "unknown harness LLM provider", 500, {"provider": name})
