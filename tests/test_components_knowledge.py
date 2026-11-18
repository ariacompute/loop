"""Tests for the knowledge loop, graph query, RAG and notifier batch."""

from __future__ import annotations

import pytest

from loop.components.envelope import assemble_envelope
from loop.components.graph import GraphQuery
from loop.components.knowledge import KnowledgeLoop
from loop.components.notify import NotifyHub
from loop.components.rag import RagIndex
from loop.errors import KNOWLEDGE_INVALID, LoopError


def _answer(degraded=False):
    return assemble_envelope(
        answer_id="a1",
        result={"text": "GPU OOM root cause", "confidence": 0.9, "degraded": degraded},
    )


def test_knowledge_loop_report_to_knowledge_and_gates():
    loop = KnowledgeLoop()
    with pytest.raises(LoopError) as exc:
        loop.from_report(doc_id="d1", title="t", answer=_answer(), approved=False)
    assert exc.value.code == KNOWLEDGE_INVALID
    with pytest.raises(LoopError):
        loop.from_report(doc_id="d1", title="t", answer=_answer(degraded=True), approved=True)
    with pytest.raises(LoopError):
        loop.from_report(doc_id="d1", title="t", answer=_answer(), approved=True, doc_type="bad")

    ref = loop.from_report(doc_id="d1", title="Post", answer=_answer(), approved=True)
    assert ref == "okf:/d1.md@1"
    loop.store.cite(ref)
    assert loop.citation_count("d1") == 1
    assert "okf:/d1.md" in loop.search("GPU")


def test_knowledge_loop_stale():
    from loop.contracts.storage import InMemoryKnowledgeStore, KnowledgeDoc

    store = InMemoryKnowledgeStore()
    store.put(KnowledgeDoc(id="s", type="SOP", title="s", stale_after=10))
    loop = KnowledgeLoop(store)
    assert [d.id for d in loop.stale()] == ["s"]


def test_graph_query():
    graph = GraphQuery()
    graph.add_relation("A", "depends_on", "B")
    graph.add_relation("B", "affects", "C")
    assert graph.query("A", "depends_on")[0].target == "B"
    assert graph.query("A", "other") == ()
    assert len(graph.neighbours("B")) == 2


def test_rag_index():
    rag = RagIndex()
    rag.store.put(
        __import__("loop.contracts.storage", fromlist=["KnowledgeDoc"]).KnowledgeDoc(
            id="k", type="incident", title="GPU OOM", body="memory"
        )
    )
    assert len(rag.retrieve("GPU")) == 1
    assert rag.retrieve("GPU", top_k=0) == []
    assert rag.retrieve("nothing") == []


def test_notify_hub():
    hub = NotifyHub(kinds=("slack",))
    hub.register_kind("dingtalk")
    assert hub.publish("slack", "msg") is True
    assert hub.publish("dingtalk", "msg") is True
    assert hub.publish("unknown", "msg") is False
    assert hub.delivered() == ("slack", "dingtalk")
