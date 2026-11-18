"""Platform contracts: the stable, read-only core shared by every layer.

The four-element AI output envelope and the storage SPIs. Nothing here imports
components, plugins or app layers.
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
    BACKEND_AGENTMEM,
    BACKEND_MEMORY,
    BACKEND_POSTGRES,
    STORAGE_BACKENDS,
    current_subject,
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
    StorageBundle,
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
    "BACKEND_AGENTMEM",
    "BACKEND_MEMORY",
    "BACKEND_POSTGRES",
    "STORAGE_BACKENDS",
    "current_subject",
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
    "StorageBundle",
]
