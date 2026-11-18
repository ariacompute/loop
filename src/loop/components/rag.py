"""In-memory RAG retrieval skeleton with citable hits.

A production store may replace the in-memory backend; the retrieval contract
(query → citable hits) stays identical so plugins do not change.
"""

from __future__ import annotations

from ..contracts.storage import InMemoryKnowledgeStore, Hit


class RagIndex:
    def __init__(self, store: InMemoryKnowledgeStore | None = None) -> None:
        self.store = store or InMemoryKnowledgeStore()

    def retrieve(self, question: str, *, top_k: int = 5) -> list[Hit]:
        if top_k <= 0:
            return []
        return self.store.query(question)[:top_k]
