"""Knowledge loop: versioned entries, citations, staleness and报告转知识 (GC-10)."""

from __future__ import annotations

from ..contracts.answer import AIAnswerEnvelope
from ..contracts.storage import InMemoryKnowledgeStore, KnowledgeDoc, KnowledgeStore
from ..errors import KNOWLEDGE_INVALID, LoopError


class KnowledgeLoop:
    """Facade over the knowledge SPI used by plugins and the assistant."""

    def __init__(self, store: KnowledgeStore | None = None) -> None:
        self.store = store if store is not None else InMemoryKnowledgeStore()

    def from_report(
        self,
        *,
        doc_id: str,
        title: str,
        answer: AIAnswerEnvelope,
        doc_type: str = "postmortem",
        approved: bool = False,
    ) -> str:
        """报告转知识 (闸口3): requires explicit human approval and a finalisable answer."""
        if not approved:
            raise LoopError(KNOWLEDGE_INVALID, "ingest gate not approved")
        if not answer.can_finalize():
            raise LoopError(KNOWLEDGE_INVALID, "degraded answer cannot be ingested")
        if doc_type not in {"incident", "runbook", "SOP", "postmortem"}:
            raise LoopError(KNOWLEDGE_INVALID, f"unsupported knowledge type {doc_type}")
        return self.store.put(
            KnowledgeDoc(
                id=doc_id,
                type=doc_type,
                title=title,
                body=answer.conclusion.text,
                sources=tuple(e.ref for e in answer.evidence),
            )
        )

    def citation_count(self, doc_id: str) -> int:
        return self.store.citation_count(doc_id)

    def stale(self) -> tuple[KnowledgeDoc, ...]:
        return tuple(self.store.stale())

    def search(self, text: str) -> list[str]:
        return [hit.citation for hit in self.store.query(text)]
