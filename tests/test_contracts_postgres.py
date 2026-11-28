"""Offline tests for the PostgreSQL/RLS backend using fake connections."""

from __future__ import annotations

import json

import pytest

from loop.contracts.postgres import PostgresBackend, _migration_statements
from loop.contracts.storage import Edge, KnowledgeDoc, current_subject
from loop.errors import (
    GRAPH_INVALID,
    KNOWLEDGE_INVALID,
    PG_MIGRATION_FAILED,
    PG_UNAVAILABLE,
    LoopError,
)


class FakeCursor:
    def __init__(self, results=None, rowcount=1, fail=False) -> None:
        self.calls: list[tuple[str, tuple | None]] = []
        self._results = [list(rows) for rows in (results or [])]
        self.rowcount = rowcount
        self.fail = fail
        self.closed = False

    def execute(self, sql: str, params=None) -> None:
        if self.fail:
            raise RuntimeError("simulated driver failure")
        self.calls.append((sql, params))

    def fetchone(self):
        if not self._results:
            return None
        rows = self._results[0]
        if not rows:
            self._results.pop(0)
            return None
        return rows.pop(0)

    def fetchall(self):
        if not self._results:
            return []
        return list(self._results.pop(0))

    def close(self) -> None:
        self.closed = True


class FakeConn:
    def __init__(self, cursor: FakeCursor) -> None:
        self.cursor_obj = cursor
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return self.cursor_obj

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1

    def close(self) -> None:
        self.closed = True


def make_backend(results=None, rowcount=1, fail=False):
    cursor = FakeCursor(results=results, rowcount=rowcount, fail=fail)
    conn = FakeConn(cursor)
    return PostgresBackend(
        dsn="fake-dsn", subject="alice", connection_factory=lambda: conn
    ), conn, cursor


def test_migrate_applies_all_statements():
    statements = _migration_statements("migrations")
    backend, conn, cursor = make_backend()
    backend.migrate()
    assert len([c for c in cursor.calls if c[0] in statements]) == len(statements)
    forced = [s for s in statements if "FORCE ROW LEVEL SECURITY" in s]
    assert len(forced) == 4
    assert all(s.startswith("ALTER TABLE") for s in forced)
    assert not any(s.startswith("FORCE") for s in statements)
    assert any("PRIMARY KEY (subject, id)" in statement for statement in statements)
    blocks = [s for s in statements if s.startswith("DO $$")]
    assert len(blocks) == 2
    assert all("pg_get_constraintdef" in s for s in blocks)
    assert cursor.calls[0][0] == "SELECT set_config('app.subject', %s, true)"
    assert cursor.calls[0][1] == ("alice",)
    assert conn.commits == 1 and cursor.closed and conn.closed


def test_migration_statements_strip_comments_before_splitting(tmp_path):
    (tmp_path / "001_test.sql").write_text(
        "-- header with a semicolon; must not become SQL\n"
        "CREATE TABLE demo (id TEXT PRIMARY KEY);\n"
        "DO $$\nBEGIN\n    IF 1 = 1 THEN\n        PERFORM 1;\n    END IF;\nEND $$;\n",
        encoding="utf-8",
    )
    assert _migration_statements(str(tmp_path)) == [
        "CREATE TABLE demo (id TEXT PRIMARY KEY)",
        "DO $$\nBEGIN\n    IF 1 = 1 THEN\n        PERFORM 1;\n    END IF;\nEND $$",
    ]


def test_migration_statements_are_valid_postgres_sql():
    pglast = pytest.importorskip("pglast")
    from pglast.parser import ParseError

    for statement in _migration_statements("migrations"):
        try:
            pglast.parse_sql(statement)
        except ParseError as exc:
            pytest.fail(f"invalid migration statement: {statement}\n{exc}")


def test_migrate_fails_closed_without_migrations(tmp_path):
    backend, _, _ = make_backend()
    backend.migrations_dir = str(tmp_path)
    with pytest.raises(LoopError) as exc:
        backend.migrate()
    assert exc.value.code == PG_MIGRATION_FAILED


def test_migrate_reports_statement_position_and_sqlstate(tmp_path) -> None:
    class DriverError(Exception):
        sqlstate = "42S01"

    class SqlFailureCursor(FakeCursor):
        def execute(self, sql: str, params=None) -> None:
            if sql.strip().startswith("CREATE TABLE"):
                raise DriverError("simulated duplicate table")
            super().execute(sql, params)

    (tmp_path / "001.sql").write_text("CREATE TABLE x (id TEXT);", encoding="utf-8")
    conn = FakeConn(SqlFailureCursor())
    backend = PostgresBackend(
        dsn="fake-dsn",
        subject="alice",
        migrations_dir=str(tmp_path),
        connection_factory=lambda: conn,
    )
    with pytest.raises(LoopError) as exc:
        backend.migrate()
    assert exc.value.code == PG_MIGRATION_FAILED
    assert exc.value.detail == {"statement_index": 0, "sqlstate": "42S01"}
    assert "fake-dsn" not in str(exc.value)
    assert conn.rollbacks == 1


def test_legacy_pk_migration_discovers_constraint_name() -> None:
    statements = "\n".join(_migration_statements("migrations"))
    assert "DROP CONSTRAINT IF EXISTS" not in statements
    assert statements.count("SELECT conname INTO pk_name") == 2
    assert statements.count("EXECUTE format(") == 2


def test_request_subject_overrides_default():
    backend, _, cursor = make_backend()
    token = current_subject.set("bob")
    try:
        backend.migrate()
    finally:
        current_subject.reset(token)
    assert cursor.calls[0][1] == ("bob",)


def test_session_failure_is_redacted():
    backend, conn, _ = make_backend(fail=True)
    with pytest.raises(LoopError) as exc:
        backend.migrate()
    assert exc.value.code == PG_UNAVAILABLE
    assert "fake-dsn" not in exc.value.message
    assert conn.rollbacks == 1


def test_session_wraps_operation_failure() -> None:
    backend, conn, _ = make_backend(fail=True)
    with pytest.raises(LoopError) as exc:
        with backend.session():
            pass
    assert exc.value.code == PG_UNAVAILABLE
    assert "fake-dsn" not in exc.value.message
    assert conn.rollbacks == 1


def test_bundle_exposes_all_stores():
    backend, _, _ = make_backend()
    bundle = backend.bundle()
    assert bundle.knowledge is backend.knowledge
    assert bundle.graph is backend.graph
    assert bundle.events is backend.events
    assert bundle.notifier is backend.notifier


def test_put_validation():
    backend, _, _ = make_backend()
    with pytest.raises(LoopError) as exc:
        backend.knowledge.put(KnowledgeDoc(id="", type="runbook", title=""))
    assert exc.value.code == KNOWLEDGE_INVALID


def test_put_new_and_existing_version():
    backend, _, cursor = make_backend(results=[[], [(3,)], []])
    doc = KnowledgeDoc(id="k1", type="runbook", title="t", body="b", sources=("s1",))
    assert backend.knowledge.put(doc) == "okf:/k1.md@1"
    assert backend.knowledge.put(doc) == "okf:/k1.md@4"
    insert = [c for c in cursor.calls if c[0].strip().startswith("INSERT INTO loop_knowledge")][0]
    assert "ON CONFLICT (subject, id)" in insert[0]
    assert json.loads(insert[1][5]) == ["s1"]


def test_get_found_and_missing():
    row = ("k1", "runbook", "title", "body", '["s"]', 7, 2)
    backend, _, _ = make_backend(results=[[row]])
    assert backend.knowledge.get("okf:/k1.md@2").version == 2
    backend2, _, _ = make_backend(results=[[]])
    assert backend2.knowledge.get("k1") is None


def test_get_with_list_sources():
    row = ("k1", "runbook", "title", "body", ["s"], None, 1)
    backend, _, _ = make_backend(results=[[row]])
    assert backend.knowledge.get("k1").sources == ("s",)


def test_query_scores_and_sorts():
    rows = [
        ("a", "runbook", "CPU spike", "cpu high", "[]", None, 1),
        ("b", "runbook", "disk", "nothing", "[]", None, 1),
    ]
    backend, _, _ = make_backend(results=[rows])
    hits = backend.knowledge.query("cpu")
    assert [hit.doc_id for hit in hits] == ["a"]
    assert hits[0].snippet == "cpu high"


def test_query_no_tokens():
    backend, _, _ = make_backend(results=[[]])
    assert backend.knowledge.query("") == []


def test_query_skips_null_rows():
    backend, _, _ = make_backend(results=[[None]])
    assert backend.knowledge.query("anything") == []


def test_remove():
    backend, _, _ = make_backend(rowcount=1)
    assert backend.knowledge.remove("k1") is True
    backend2, _, _ = make_backend(rowcount=0)
    assert backend2.knowledge.remove("missing") is False


def test_cite_and_count():
    backend, _, _ = make_backend(results=[[(4,)]])
    backend.knowledge.cite("okf:/k1.md@1")
    assert backend.knowledge.citation_count("k1") == 4
    backend2, _, _ = make_backend(results=[[]])
    assert backend2.knowledge.citation_count("missing") == 0


def test_stale_and_all():
    row = ("k1", "runbook", "t", "b", "[]", 5, 1)
    backend, _, _ = make_backend(results=[[row]])
    assert [doc.id for doc in backend.knowledge.stale()] == ["k1"]
    backend2, _, _ = make_backend(results=[[row]])
    assert [doc.id for doc in backend2.knowledge.all()] == ["k1"]


def test_graph_validation():
    backend, _, _ = make_backend()
    with pytest.raises(LoopError) as exc:
        backend.graph.add_edge(Edge(source="", relation="r", target="t"))
    assert exc.value.code == GRAPH_INVALID


def test_graph_reads_and_writes():
    backend, _, _ = make_backend(results=[])
    backend.graph.add_edge(Edge("a", "depends_on", "b"))
    edge = ("a", "depends_on", "b")
    reader, _, _ = make_backend(results=[[edge], [edge], [edge]])
    assert reader.graph.query("a", "depends_on")[0].target == "b"
    assert reader.graph.neighbours("b")[0].source == "a"
    assert reader.graph.all()[0].relation == "depends_on"


def test_events_roundtrip():
    backend, _, _ = make_backend(results=[])
    backend.events.publish({"kind": "audit"})
    backend2, _, _ = make_backend(results=[[[{"kind": "audit"}]]])
    assert backend2.events.recent(5) == [{"kind": "audit"}]
    assert backend2.events.recent(0) == []


def test_events_with_dict_payload():
    backend, _, _ = make_backend(results=[[[{"kind": "a"}]]])
    assert backend.events.recent() == [{"kind": "a"}]


def test_notifier():
    backend, _, _ = make_backend(results=[[]])
    assert backend.notifier.send("", "") is False
    assert backend.notifier.send("slack", "msg") is True
    backend2, _, _ = make_backend(results=[[["slack"], ["teams"]]])
    assert backend2.notifier.delivered() == ("slack", "teams")
