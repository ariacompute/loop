"""Offline tests for the agentmem HTTP backend using httpx.MockTransport."""

from __future__ import annotations

import json

import httpx
import pytest

from loop.contracts.agentmem import (
    AgentMemClient,
    AgentMemGraphStore,
    AgentMemKnowledgeStore,
)
from loop.contracts.storage import Edge, KnowledgeDoc
from loop.errors import AGENTMEM_UNAVAILABLE, GRAPH_INVALID, KNOWLEDGE_INVALID, LoopError


def make_client(handler, token="secret-token"):
    transport = httpx.MockTransport(handler)
    client = httpx.Client(base_url="http://agentmem.test", transport=transport)
    return AgentMemClient(
        base_url="http://agentmem.test", token=token, client=client
    )


def json_response(data, status=200):
    return httpx.Response(status, json=data)


def test_client_sends_bearer_and_receives_json():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("Authorization")
        return json_response({"ok": True})

    client = make_client(handler)
    assert client.request("GET", "/v1/concepts") == {"ok": True}
    assert seen["auth"] == "Bearer secret-token"


def test_client_404_allowed():
    client = make_client(lambda request: json_response({}, 404))
    assert client.request("GET", "/v1/knowledge", not_found_ok=True) is None


def test_client_rejects_errors_without_leaking_details():
    client = make_client(
        lambda request: httpx.Response(500, text="dsn=secret password=secret")
    )
    with pytest.raises(LoopError) as exc:
        client.request("GET", "/v1/knowledge")
    assert exc.value.code == AGENTMEM_UNAVAILABLE
    assert "secret" not in exc.value.message


def test_client_invalid_json():
    client = make_client(lambda request: httpx.Response(200, text="not-json"))
    with pytest.raises(LoopError) as exc:
        client.request("GET", "/v1/knowledge")
    assert exc.value.code == AGENTMEM_UNAVAILABLE


def test_client_timeout():
    def handler(request):
        raise httpx.TimeoutException("slow")

    with pytest.raises(LoopError) as exc:
        make_client(handler).request("GET", "/v1/knowledge")
    assert exc.value.code == AGENTMEM_UNAVAILABLE


def test_client_transport_error():
    def handler(request):
        raise httpx.ConnectError("offline")

    with pytest.raises(LoopError) as exc:
        make_client(handler).request("GET", "/v1/knowledge")
    assert exc.value.code == AGENTMEM_UNAVAILABLE


def test_put_validation():
    store = AgentMemKnowledgeStore(make_client(lambda r: json_response({})))
    with pytest.raises(LoopError) as exc:
        store.put(KnowledgeDoc(id="", type="runbook", title=""))
    assert exc.value.code == KNOWLEDGE_INVALID


def test_put_posts_expected_payload():
    captured = {}

    def handler(request):
        captured["payload"] = json.loads(request.content)
        return json_response({"concept_id": "k1"})

    store = AgentMemKnowledgeStore(make_client(handler))
    doc = KnowledgeDoc(
        id="k1", type="runbook", title="title", body="body", sources=("s1",), stale_after=9
    )
    assert store.put(doc) == "okf:/k1.md@1"
    assert captured["payload"]["document"]["body"] == "body"
    assert store.put(doc) == "okf:/k1.md@2"


def test_get_hit_and_miss():
    def hit(request):
        return json_response(
            {"concept_id": "k1", "type": "runbook", "title": "t", "body": "b"}
        )

    store = AgentMemKnowledgeStore(make_client(hit))
    store.put(KnowledgeDoc("k1", "runbook", "t", "b", ("s1",)))
    doc = store.get("okf:/k1.md@1")
    assert doc is not None and doc.sources == ("s1",) and doc.version == 1

    missing = AgentMemKnowledgeStore(make_client(lambda r: json_response({}, 404)))
    assert missing.get("k1") is None


def test_get_defaults_without_cache():
    store = AgentMemKnowledgeStore(make_client(lambda r: json_response({})))
    doc = store.get("k9")
    assert doc is not None and doc.type == "runbook" and doc.version == 1


def test_query_maps_and_sorts_hits():
    def handler(request):
        return json_response(
            {
                "hits": [
                    {"concept_id": "a", "score": 0.3, "snippet": "x", "citation": "c1"},
                    {"concept_id": "b", "score": 0.9, "snippet": "y", "citation": "c2"},
                ]
            }
        )

    store = AgentMemKnowledgeStore(make_client(handler), top_k=7)
    hits = store.query("cpu")
    assert [hit.doc_id for hit in hits] == ["b", "a"]
    assert hits[0].citation == "c2"


def test_query_hit_defaults():
    store = AgentMemKnowledgeStore(make_client(lambda r: json_response({"hits": [{}]})))
    hit = store.query("x")[0]
    assert hit.doc_id == "" and hit.score == 0.0


def test_remove_is_fail_closed():
    store = AgentMemKnowledgeStore(make_client(lambda r: json_response({})))
    assert store.remove("k1") is False


def test_citations_stale_and_all():
    store = AgentMemKnowledgeStore(make_client(lambda r: json_response({})))
    store.put(KnowledgeDoc("k1", "runbook", "t", "b", stale_after=5))
    store.put(KnowledgeDoc("k2", "runbook", "t", "b"))
    assert [doc.id for doc in store.stale()] == ["k1"]
    store.cite("okf:/k1.md@1")
    assert store.citation_count("k1") == 1
    assert store.citation_count("unknown") == 0
    assert len(store.all()) == 2


def test_graph_validation():
    store = AgentMemGraphStore(make_client(lambda r: json_response({})))
    with pytest.raises(LoopError) as exc:
        store.add_edge(Edge("", "r", "t"))
    assert exc.value.code == GRAPH_INVALID


def test_graph_local_edges():
    store = AgentMemGraphStore(make_client(lambda r: json_response({"hits": []})))
    store.add_edge(Edge("a", "depends_on", "b"))
    assert store.query("a", "depends_on")[0].target == "b"
    assert store.neighbours("b")[0].source == "a"
    assert store.all()[0].relation == "depends_on"


def test_graph_rag_fallback():
    def handler(request):
        payload = json.loads(request.content)
        assert payload["query"] == "a"
        return json_response({"hits": [{"concept_id": "b", "score": 0.8}]})

    store = AgentMemGraphStore(make_client(handler))
    edges = store.query("a", "")
    assert edges[0].relation == "related_to" and edges[0].target == "b"
