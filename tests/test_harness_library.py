"""Tests for the experience library and its storage-SPI index."""

from __future__ import annotations

from pathlib import Path

import pytest

from loop.contracts.storage import InMemoryEventSource, InMemoryGraphStore, InMemoryKnowledgeStore
from loop.errors import HARNESS_INVALID, LoopError
from loop.harness import HarnessStore
from loop.harness.library import (
    ExperienceEntry,
    ExperienceIndexer,
    append_experience,
    parse_experience,
    read_entries,
    render_experience,
    retrieve,
)


def _entry(identifier: str = "e1", applies: str = "ops") -> ExperienceEntry:
    return ExperienceEntry(identifier, "lesson", "body text", applies, "h1", "harness:h1")


def test_entry_conversion_and_rendering() -> None:
    assert ExperienceEntry.from_dict(_entry().to_dict()) == _entry()
    with pytest.raises(LoopError):
        ExperienceEntry.from_dict("not a dict")
    with pytest.raises(LoopError):
        ExperienceEntry.from_dict({"id": "e1"})
    text = render_experience((_entry(),))
    assert text.startswith("# ")
    assert parse_experience(text) == (_entry(),)


def test_parse_experience_skips_comments_and_rejects_bad_json() -> None:
    assert parse_experience("\n# comment\n") == ()
    with pytest.raises(LoopError) as exc:
        parse_experience("{bad")
    assert exc.value.code == HARNESS_INVALID


def test_append_experience(tmp_path: Path) -> None:
    store = HarnessStore(tmp_path / "harness")
    entries = append_experience(store, _entry())
    assert len(entries) == 1
    assert read_entries(store) == entries
    assert append_experience(store, _entry()) == entries
    with pytest.raises(LoopError):
        append_experience(store, ExperienceEntry("", "t", "b"))
    with pytest.raises(LoopError):
        append_experience(store, ExperienceEntry("x", "t", ""))


def test_retrieve() -> None:
    entries = (_entry("a", "ops"), _entry("b", "general"), _entry("c", "ops"))
    assert [item.id for item in retrieve(entries, "ops")] == ["a", "c", "b"]
    assert [item.id for item in retrieve(entries, "general")] == ["b"]
    assert retrieve(entries, "ops", limit=0) == ()


def test_indexer_writes_all_protocols() -> None:
    knowledge = InMemoryKnowledgeStore()
    graph = InMemoryGraphStore()
    events = InMemoryEventSource()
    indexer = ExperienceIndexer(knowledge, graph, events)
    ref = indexer.index(_entry())
    assert ref.startswith("okf:/harness-exp-")
    assert knowledge.citation_count(ref.split("@")[0].removeprefix("okf:/").removesuffix(".md")) == 1
    assert {edge.relation for edge in graph.all()} == {"derived_from", "applies_to"}
    assert events.recent()[-1]["type"] == "harness.experience"
    indexer.index(_entry("blank", ""))
    assert any(edge.target in {"base", "general"} for edge in graph.all())
    indexer.index_run("run-1", "h1", True)
    assert events.recent()[-1]["type"] == "harness.run"
