"""Experience library: file source of truth plus storage-SPI indexing."""

from __future__ import annotations

import json
from dataclasses import dataclass

from ..audit import fingerprint
from ..contracts.storage import Edge, EventSource, GraphStore, KnowledgeDoc, KnowledgeStore
from ..errors import HARNESS_INVALID, LoopError
from .versions import HarnessStore

HEADER = "# Harness experience library\n# One JSON object per non-comment line.\n"


@dataclass(frozen=True)
class ExperienceEntry:
    id: str
    title: str
    body: str
    applies_to: str = "general"
    harness_version: str = ""
    evidence_ref: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "body": self.body,
            "applies_to": self.applies_to,
            "harness_version": self.harness_version,
            "evidence_ref": self.evidence_ref,
        }

    @classmethod
    def from_dict(cls, data: object) -> "ExperienceEntry":
        if not isinstance(data, dict):
            raise LoopError(HARNESS_INVALID, "experience entry must be an object")
        keys = ("id", "title", "body", "applies_to", "harness_version", "evidence_ref")
        if any(not isinstance(data.get(key), str) for key in keys):
            raise LoopError(HARNESS_INVALID, "experience entry fields must be strings")
        return cls(**{key: str(data[key]) for key in keys})


def render_experience(entries: tuple[ExperienceEntry, ...]) -> str:
    """Render the library file: comments first, then one JSON object per entry."""
    lines = [HEADER.rstrip("\n")]
    lines.extend(json.dumps(entry.to_dict(), ensure_ascii=False, sort_keys=True) for entry in entries)
    return "\n".join(lines) + "\n"


def parse_experience(text: str) -> tuple[ExperienceEntry, ...]:
    """Parse the library file, ignoring blank and comment lines."""
    entries: list[ExperienceEntry] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            data = json.loads(stripped)
        except ValueError as exc:
            raise LoopError(HARNESS_INVALID, "experience library contains invalid JSON") from exc
        entries.append(ExperienceEntry.from_dict(data))
    return tuple(entries)


def read_entries(store: HarnessStore) -> tuple[ExperienceEntry, ...]:
    return parse_experience(store.read_experience())


def append_experience(store: HarnessStore, entry: ExperienceEntry) -> tuple[ExperienceEntry, ...]:
    """Append one entry and atomically replace the authoritative file."""
    if not entry.id or not entry.body:
        raise LoopError(HARNESS_INVALID, "experience requires id and body")
    entries = read_entries(store)
    if any(item.id == entry.id for item in entries):
        return entries
    entries = entries + (entry,)
    store.write_experience(render_experience(entries))
    return entries


def retrieve(
    entries: tuple[ExperienceEntry, ...],
    category: str,
    *,
    limit: int = 3,
) -> tuple[ExperienceEntry, ...]:
    """Opt-in retrieval: exact category first, then general lessons."""
    if limit <= 0:
        return ()
    exact = tuple(item for item in entries if item.applies_to == category and category != "general")
    general = tuple(item for item in entries if item.applies_to == "general")
    return (exact + general)[:limit]


class ExperienceIndexer:
    """Index library entries through the existing storage protocols."""

    def __init__(self, knowledge: KnowledgeStore, graph: GraphStore, events: EventSource) -> None:
        self.knowledge = knowledge
        self.graph = graph
        self.events = events

    def index(self, entry: ExperienceEntry) -> str:
        doc_id = f"harness-exp-{fingerprint(entry.id)}"
        ref = self.knowledge.put(
            KnowledgeDoc(
                id=doc_id,
                type="experience",
                title=entry.title,
                body=entry.body,
                sources=(entry.evidence_ref,) if entry.evidence_ref else (),
                stale_after=30,
            )
        )
        self.knowledge.cite(ref)
        self.graph.add_edge(
            Edge(source=doc_id, relation="derived_from", target=entry.harness_version or "base")
        )
        self.graph.add_edge(
            Edge(source=doc_id, relation="applies_to", target=entry.applies_to or "general")
        )
        self.events.publish({"type": "harness.experience", "ref": ref, "id": doc_id})
        return ref

    def index_run(self, run_id: str, version: str, adopted: bool) -> None:
        self.events.publish(
            {
                "type": "harness.run",
                "run_id": fingerprint(run_id),
                "version": version,
                "adopted": adopted,
            }
        )
