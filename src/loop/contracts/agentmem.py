"""agentmem HTTP backend implementing loop's storage SPI.

agentmem owns Knowledge bodies (OKF+Git) and RAG projections; loop talks to it
over HTTP with its own Bearer token. The user token is never forwarded. Errors
are redacted and failures are fail-closed: no silent mock fallback.
"""

from __future__ import annotations

from typing import Any

import httpx

from ..errors import AGENTMEM_UNAVAILABLE, GRAPH_INVALID, KNOWLEDGE_INVALID, LoopError
from .storage import Edge, Hit, KnowledgeDoc


class AgentMemClient:
    """Shared, redacting HTTP client for the agentmem /v1 API."""

    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        timeout: float = 5.0,
        transport: Any = None,
        client: Any = None,
    ) -> None:
        self._token = token
        self._client = client or httpx.Client(
            base_url=base_url, timeout=timeout, transport=transport
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        payload: dict | None = None,
        params: dict | None = None,
        not_found_ok: bool = False,
    ) -> Any:
        try:
            response = self._client.request(
                method,
                path,
                json=payload,
                params=params,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Content-Type": "application/json",
                },
            )
        except httpx.TimeoutException as exc:
            raise LoopError(AGENTMEM_UNAVAILABLE, "agentmem request timed out") from exc
        except httpx.HTTPError as exc:
            raise LoopError(AGENTMEM_UNAVAILABLE, "agentmem request failed") from exc
        if response.status_code == 404 and not_found_ok:
            return None
        if response.status_code >= 400:
            raise LoopError(AGENTMEM_UNAVAILABLE, "agentmem request rejected")
        try:
            return response.json()
        except ValueError as exc:
            raise LoopError(AGENTMEM_UNAVAILABLE, "agentmem returned invalid json") from exc


def _doc_id(ref: str) -> str:
    return ref.split("@", 1)[0].removeprefix("okf:/").removesuffix(".md")


class AgentMemKnowledgeStore:
    """Knowledge + RAG projection over agentmem's /v1 endpoints."""

    def __init__(self, client: AgentMemClient, *, top_k: int = 20) -> None:
        self.client = client
        self.top_k = top_k
        self._docs: dict[str, KnowledgeDoc] = {}
        self._citations: dict[str, int] = {}

    def put(self, doc: KnowledgeDoc) -> str:
        if not doc.id or not doc.type:
            raise LoopError(KNOWLEDGE_INVALID, "knowledge doc requires id and type")
        version = 1 if doc.id not in self._docs else self._docs[doc.id].version + 1
        self.client.request(
            "POST",
            "/v1/knowledge",
            payload={
                "concept_id": doc.id,
                "document": {
                    "type": doc.type,
                    "title": doc.title,
                    "description": "",
                    "body": doc.body,
                    "tags": [],
                    "visibility": "",
                    "owner": "",
                },
            },
        )
        self._docs[doc.id] = KnowledgeDoc(
            id=doc.id,
            type=doc.type,
            title=doc.title,
            body=doc.body,
            sources=doc.sources,
            stale_after=doc.stale_after,
            version=version,
        )
        return f"okf:/{doc.id}.md@{version}"

    def get(self, ref: str) -> KnowledgeDoc | None:
        doc_id = _doc_id(ref)
        data = self.client.request(
            "GET", "/v1/knowledge", params={"id": doc_id}, not_found_ok=True
        )
        if data is None:
            return None
        cached = self._docs.get(doc_id)
        return KnowledgeDoc(
            id=str(data.get("concept_id", doc_id)),
            type=str(data.get("type", "runbook")),
            title=str(data.get("title", "")),
            body=str(data.get("body", "")),
            sources=cached.sources if cached else (),
            stale_after=cached.stale_after if cached else None,
            version=cached.version if cached else 1,
        )

    def query(self, text: str) -> list[Hit]:
        data = self.client.request(
            "POST", "/v1/query", payload={"query": text, "top_k": self.top_k}
        )
        hits = [
            Hit(
                doc_id=str(item.get("concept_id", "")),
                score=float(item.get("score", 0.0)),
                snippet=str(item.get("snippet", "")),
                citation=str(item.get("citation", "")),
            )
            for item in data.get("hits", [])
        ]
        hits.sort(key=lambda hit: (-hit.score, hit.doc_id))
        return hits

    def remove(self, doc_id: str) -> bool:
        # agentmem's public API has no delete route: fail closed, never pretend.
        return False

    def cite(self, ref: str) -> None:
        doc_id = _doc_id(ref)
        self._citations[doc_id] = self._citations.get(doc_id, 0) + 1

    def citation_count(self, doc_id: str) -> int:
        return self._citations.get(doc_id, 0)

    def stale(self) -> list[KnowledgeDoc]:
        return [
            doc
            for doc in self._docs.values()
            if doc.stale_after is not None and self._citations.get(doc.id, 0) == 0
        ]

    def all(self) -> tuple[KnowledgeDoc, ...]:
        return tuple(self._docs.values())


class AgentMemGraphStore:
    """Graph view: local projection first, RAG hits as a fallback relation view."""

    def __init__(self, client: AgentMemClient, *, top_k: int = 20) -> None:
        self.client = client
        self.top_k = top_k
        self._edges: list[Edge] = []

    def add_edge(self, edge: Edge) -> None:
        if not edge.source or not edge.relation or not edge.target:
            raise LoopError(GRAPH_INVALID, "graph edge requires source, relation and target")
        self._edges.append(edge)

    def query(self, source: str, relation: str) -> list[Edge]:
        local = [
            edge
            for edge in self._edges
            if edge.source == source and (not relation or edge.relation == relation)
        ]
        if local:
            return local
        data = self.client.request(
            "POST",
            "/v1/query",
            payload={"query": f"{source} {relation}".strip(), "top_k": self.top_k},
        )
        return [
            Edge(
                source=source,
                relation=relation or "related_to",
                target=str(item.get("concept_id", "")),
            )
            for item in data.get("hits", [])
        ]

    def neighbours(self, node: str) -> list[Edge]:
        return [edge for edge in self._edges if edge.source == node or edge.target == node]

    def all(self) -> tuple[Edge, ...]:
        return tuple(self._edges)
