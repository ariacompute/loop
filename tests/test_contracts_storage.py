"""Tests for the in-memory storage SPI."""

from __future__ import annotations

import pytest

from loop.contracts.storage import (
    Edge,
    InMemoryEventSource,
    InMemoryGraphStore,
    InMemoryKnowledgeStore,
    InMemoryNotifier,
    KnowledgeDoc,
    MemoryStorage,
    current_subject,
    request_subject,
)
from loop.errors import GRAPH_INVALID, KNOWLEDGE_INVALID, LoopError


def test_request_subject_context_is_scoped():
    assert current_subject.get() == ""
    with request_subject("alice"):
        assert current_subject.get() == "alice"
        with request_subject("bob"):
            assert current_subject.get() == "bob"
        assert current_subject.get() == "alice"
    assert current_subject.get() == ""


def test_knowledge_store_put_get_version_cite_stale_query_remove():
    store = InMemoryKnowledgeStore()
    doc = KnowledgeDoc(id="inc-1", type="incident", title="GPU OOM", body="utilization high")
    ref = store.put(doc)
    assert ref == "okf:/inc-1.md@1"
    assert store.get(ref) == doc
    store.cite(ref)
    assert store.citation_count("inc-1") == 1
    store.cite("okf:/missing.md")
    assert store.citation_count("missing") == 0
    hits = store.query("GPU")
    assert hits and hits[0].citation == "okf:/inc-1.md"
    assert store.query("完全不相关") == []

    ref2 = store.put(KnowledgeDoc(id="inc-1", type="incident", title="v2", body="GPU body"))
    assert ref2.endswith("@2")
    assert store.get("okf:/inc-1.md").version == 2
    assert len(store.all()) == 1
    assert store.remove("inc-1") is True
    assert store.remove("inc-1") is False
    assert store.get("okf:/inc-1.md") is None


def test_knowledge_store_stale_rule():
    store = InMemoryKnowledgeStore()
    store.put(KnowledgeDoc(id="a", type="SOP", title="a", stale_after=30))
    store.put(KnowledgeDoc(id="b", type="SOP", title="b", stale_after=30))
    store.cite("okf:/b.md")
    stale = store.stale()
    assert [d.id for d in stale] == ["a"]


def test_knowledge_store_rejects_invalid_doc():
    with pytest.raises(LoopError) as exc:
        InMemoryKnowledgeStore().put(KnowledgeDoc(id="", type="incident", title="x"))
    assert exc.value.code == KNOWLEDGE_INVALID


def test_graph_store():
    graph = InMemoryGraphStore()
    graph.add_edge(Edge(source="A", relation="depends_on", target="B"))
    graph.add_edge(Edge(source="B", relation="affects", target="C"))
    assert graph.query("A", "depends_on") == [Edge("A", "depends_on", "B")]
    assert graph.query("A", "") == [Edge("A", "depends_on", "B")]
    assert graph.query("A", "affects") == []
    assert len(graph.neighbours("B")) == 2
    assert len(graph.all()) == 2


def test_graph_store_rejects_invalid_edge():
    with pytest.raises(LoopError) as exc:
        InMemoryGraphStore().add_edge(Edge(source="", relation="r", target="B"))
    assert exc.value.code == GRAPH_INVALID


def test_event_source_ring_and_limit():
    source = InMemoryEventSource(capacity=2)
    source.publish({"n": 1})
    source.publish({"n": 2})
    source.publish({"n": 3})
    assert [e["n"] for e in source.recent()] == [2, 3]
    assert source.recent(0) == []
    assert source.recent(1) == [{"n": 3}]


def test_event_source_rejects_bad_capacity():
    with pytest.raises(LoopError):
        InMemoryEventSource(capacity=0)


def test_notifier():
    notifier = InMemoryNotifier()
    assert notifier.send("slack", "hello") is True
    assert notifier.send("", "hello") is False
    assert notifier.send("slack", "") is False
    assert notifier.delivered() == ("slack",)


def test_memory_storage_bundle():
    bundle = MemoryStorage()
    assert isinstance(bundle.knowledge, InMemoryKnowledgeStore)
    assert isinstance(bundle.graph, InMemoryGraphStore)
    assert isinstance(bundle.events, InMemoryEventSource)
    assert isinstance(bundle.notifier, InMemoryNotifier)
