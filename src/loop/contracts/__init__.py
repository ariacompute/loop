"""Platform contracts: the stable, read-only core shared by every layer.

P0 of the platform solution: the four-element AI output envelope and the storage
SPIs. Nothing here imports components, plugins or app layers.
"""

from __future__ import annotations

from .answer import (
    CONFIDENCE_GATE,
    MAX_EVIDENCE,
    MAX_REASONING_STEPS,
    AIAnswerEnvelope,
    Conclusion,
    EvidenceRef,
    ReasoningStep,
    envelope_from_mapping,
)
from .storage import (
    Edge,
    EventSource,
    GraphStore,
    Hit,
    InMemoryEventSource,
    InMemoryGraphStore,
    InMemoryKnowledgeStore,
    InMemoryNotifier,
    KnowledgeDoc,
    KnowledgeStore,
    MemoryStorage,
    Notifier,
)

__all__ = [
    "CONFIDENCE_GATE",
    "MAX_EVIDENCE",
    "MAX_REASONING_STEPS",
    "AIAnswerEnvelope",
    "Conclusion",
    "EvidenceRef",
    "ReasoningStep",
    "envelope_from_mapping",
    "Edge",
    "EventSource",
    "GraphStore",
    "Hit",
    "InMemoryEventSource",
    "InMemoryGraphStore",
    "InMemoryKnowledgeStore",
    "InMemoryNotifier",
    "KnowledgeDoc",
    "KnowledgeStore",
    "MemoryStorage",
    "Notifier",
]
