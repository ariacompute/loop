"""Graph query component over the GraphStore SPI (GC-07)."""

from __future__ import annotations

from ..contracts.storage import Edge, GraphStore, InMemoryGraphStore


class GraphQuery:
    """Thin, read-only graph query facade; relation semantics come from plugins."""

    def __init__(self, store: GraphStore | None = None) -> None:
        self.store = store if store is not None else InMemoryGraphStore()

    def add_relation(self, source: str, relation: str, target: str) -> None:
        self.store.add_edge(Edge(source=source, relation=relation, target=target))

    def query(self, source: str, relation: str = "") -> tuple[Edge, ...]:
        return tuple(self.store.query(source, relation))

    def neighbours(self, node: str) -> tuple[Edge, ...]:
        return tuple(self.store.neighbours(node))
