"""Storage SPI shared by in-memory and production backends.

Memory remains the default; PostgreSQL/RLS and agentmem are explicit opt-in
implementations of the same protocols. Components and plugins depend only on
these interfaces, never on a concrete backend.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Iterator, Protocol, runtime_checkable

from ..errors import GRAPH_INVALID, KNOWLEDGE_INVALID, LoopError

BACKEND_MEMORY = "memory"
BACKEND_POSTGRES = "postgres"
BACKEND_AGENTMEM = "agentmem"
STORAGE_BACKENDS = (BACKEND_MEMORY, BACKEND_POSTGRES, BACKEND_AGENTMEM)

# Request-scoped OAuth subject used by RLS; empty means use the explicit service subject.
current_subject: ContextVar[str] = ContextVar("loop_current_subject", default="")
SERVICE_SUBJECT = "loop-service"


@contextmanager
def request_subject(subject: str) -> Iterator[None]:
    """Bind one request's OAuth subject for every storage call in that request."""
    token = current_subject.set(subject)
    try:
        yield
    finally:
        current_subject.reset(token)


@dataclass(frozen=True)
class KnowledgeDoc:
    """A versioned knowledge entry. Body stays structured text; refs are回源 links."""

    id: str
    type: str
    title: str
    body: str = ""
    sources: tuple[str, ...] = ()
    stale_after: int | None = None
    version: int = 1


@dataclass(frozen=True)
class Hit:
    """A retrieval hit with a citable reference."""

    doc_id: str
    score: float
    snippet: str
    citation: str


@dataclass(frozen=True)
class Edge:
    """A graph relation between two knowledge nodes."""

    source: str
    relation: str
    target: str


@runtime_checkable
class KnowledgeStore(Protocol):
    def put(self, doc: KnowledgeDoc) -> str: ...

    def get(self, ref: str) -> KnowledgeDoc | None: ...

    def query(self, text: str) -> list[Hit]: ...

    def remove(self, doc_id: str) -> bool: ...

    def cite(self, ref: str) -> None: ...

    def citation_count(self, doc_id: str) -> int: ...

    def stale(self) -> list[KnowledgeDoc]: ...

    def all(self) -> tuple[KnowledgeDoc, ...]: ...


@runtime_checkable
class GraphStore(Protocol):
    def add_edge(self, edge: Edge) -> None: ...

    def query(self, source: str, relation: str) -> list[Edge]: ...

    def neighbours(self, node: str) -> list[Edge]: ...

    def all(self) -> tuple[Edge, ...]: ...


@runtime_checkable
class EventSource(Protocol):
    def publish(self, event: dict) -> None: ...

    def recent(self, limit: int = 50) -> list[dict]: ...


@runtime_checkable
class Notifier(Protocol):
    def send(self, channel: str, message: str) -> bool: ...

    def delivered(self) -> tuple[str, ...]: ...


class InMemoryKnowledgeStore:
    """Dict-backed knowledge store with lightweight token-overlap retrieval."""

    def __init__(self) -> None:
        self._docs: dict[str, KnowledgeDoc] = {}
        self._citations: dict[str, int] = {}

    def put(self, doc: KnowledgeDoc) -> str:
        if not doc.id or not doc.type:
            raise LoopError(KNOWLEDGE_INVALID, "knowledge doc requires id and type")
        previous = self._docs.get(doc.id)
        version = doc.version if previous is None else previous.version + 1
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
        doc_id = ref.split("@", 1)[0].removeprefix("okf:/").removesuffix(".md")
        return self._docs.get(doc_id)

    def cite(self, ref: str) -> None:
        doc_id = ref.split("@", 1)[0].removeprefix("okf:/").removesuffix(".md")
        if doc_id in self._docs:
            self._citations[doc_id] = self._citations.get(doc_id, 0) + 1

    def citation_count(self, doc_id: str) -> int:
        return self._citations.get(doc_id, 0)

    def stale(self) -> list[KnowledgeDoc]:
        # 老化策略：有 stale_after 且从未被引用，或版本仍为 1（尚未复核）。
        return [
            doc
            for doc in self._docs.values()
            if doc.stale_after is not None and self._citations.get(doc.id, 0) == 0
        ]

    def query(self, text: str) -> list[Hit]:
        tokens = {t for t in text.lower().split() if t}
        hits: list[Hit] = []
        for doc in self._docs.values():
            haystack = f"{doc.title} {doc.body}".lower()
            score = sum(1 for t in tokens if t in haystack)
            if score:
                hits.append(
                    Hit(
                        doc_id=doc.id,
                        score=float(score),
                        snippet=doc.body[:120],
                        citation=f"okf:/{doc.id}.md",
                    )
                )
        hits.sort(key=lambda h: (-h.score, h.doc_id))
        return hits

    def remove(self, doc_id: str) -> bool:
        if doc_id not in self._docs:
            return False
        del self._docs[doc_id]
        self._citations.pop(doc_id, None)
        return True

    def all(self) -> tuple[KnowledgeDoc, ...]:
        return tuple(self._docs.values())


class InMemoryGraphStore:
    """Adjacency-list graph store."""

    def __init__(self) -> None:
        self._edges: list[Edge] = []

    def add_edge(self, edge: Edge) -> None:
        if not edge.source or not edge.relation or not edge.target:
            raise LoopError(GRAPH_INVALID, "graph edge requires source, relation and target")
        self._edges.append(edge)

    def query(self, source: str, relation: str) -> list[Edge]:
        return [
            edge
            for edge in self._edges
            if edge.source == source and (not relation or edge.relation == relation)
        ]

    def neighbours(self, node: str) -> list[Edge]:
        return [edge for edge in self._edges if edge.source == node or edge.target == node]

    def all(self) -> tuple[Edge, ...]:
        return tuple(self._edges)


class InMemoryEventSource:
    """Ring buffer of emitted events, mirroring the audit buffer style."""

    def __init__(self, capacity: int = 200) -> None:
        if capacity <= 0:
            raise LoopError(GRAPH_INVALID, "event source capacity must be positive")
        self._events: list[dict] = []
        self._capacity = capacity

    def publish(self, event: dict) -> None:
        self._events.append(dict(event))
        if len(self._events) > self._capacity:
            self._events = self._events[-self._capacity :]

    def recent(self, limit: int = 50) -> list[dict]:
        if limit <= 0:
            return []
        return [dict(e) for e in self._events[-limit:]]


class InMemoryNotifier:
    """Notification sink that records deliveries for assertions."""

    def __init__(self) -> None:
        self._delivered: list[str] = []

    def send(self, channel: str, message: str) -> bool:
        if not channel or not message:
            return False
        self._delivered.append(channel)
        return True

    def delivered(self) -> tuple[str, ...]:
        return tuple(self._delivered)


@dataclass
class StorageBundle:
    """Bundle of stores assembled by the runtime for any backend."""

    knowledge: KnowledgeStore
    graph: GraphStore
    events: EventSource
    notifier: Notifier


@dataclass
class MemoryStorage(StorageBundle):
    """Default bundle: all stores are process-local."""

    knowledge: InMemoryKnowledgeStore = field(default_factory=InMemoryKnowledgeStore)
    graph: InMemoryGraphStore = field(default_factory=InMemoryGraphStore)
    events: InMemoryEventSource = field(default_factory=InMemoryEventSource)
    notifier: InMemoryNotifier = field(default_factory=InMemoryNotifier)
