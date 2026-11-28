"""PostgreSQL/RLS storage backend.

Structured state is stored with a ``subject`` column and row-level security.
Every unit of work runs in a short transaction that sets ``app.subject`` from
the request-scoped OAuth subject (parameterised, never string-interpolated).
RLS only filters rows; it is not an authorization decision — the dual gate in
``mcp.guard`` remains the sole resource-access arbiter.
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from ..errors import (
    GRAPH_INVALID,
    KNOWLEDGE_INVALID,
    PG_MIGRATION_FAILED,
    PG_UNAVAILABLE,
    LoopError,
)
from .storage import (
    Edge,
    Hit,
    KnowledgeDoc,
    StorageBundle,
    current_subject,
)

_DOLLAR_QUOTED = re.compile(r"\$\$.*?\$\$", re.DOTALL)


def _migration_statements(migrations_dir: str) -> list[str]:
    """Read versioned SQL files as the single source of truth for schema changes."""
    directory = Path(migrations_dir)
    statements: list[str] = []
    for path in sorted(directory.glob("*.sql")):
        without_comments = "\n".join(
            line.split("--", 1)[0] for line in path.read_text(encoding="utf-8").splitlines()
        )
        # DO blocks contain their own semicolons; protect them before splitting.
        protected = _DOLLAR_QUOTED.sub(
            lambda match: match.group(0).replace(";", "\x00"), without_comments
        )
        for raw in protected.split(";"):
            statement = raw.replace("\x00", ";").strip()
            if statement:
                statements.append(statement)
    return statements


def _doc_id(ref: str) -> str:
    return ref.split("@", 1)[0].removeprefix("okf:/").removesuffix(".md")


class PostgresBackend:
    """Bundle owner: holds the DSN reference and the default subject."""

    def __init__(
        self,
        *,
        dsn: str,
        subject: str,
        migrations_dir: str = "./migrations",
        connection_factory: Any = None,
    ) -> None:
        self._dsn = dsn
        self._subject = subject or "anonymous"
        self.migrations_dir = migrations_dir
        self._connect = connection_factory or self._default_connect
        self.knowledge = PostgresKnowledgeStore(self)
        self.graph = PostgresGraphStore(self)
        self.events = PostgresEventSource(self)
        self.notifier = PostgresNotifier(self)

    def _default_connect(self) -> Any:  # pragma: no cover - needs a real driver
        import psycopg

        return psycopg.connect(self._dsn)

    @contextmanager
    def session(self) -> Iterator[tuple[Any, Any]]:
        """Short transaction with a parameterised RLS subject."""
        conn = self._connect()
        try:
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT set_config('app.subject', %s, true)",
                    (current_subject.get() or self._subject,),
                )
                yield conn, cur
                conn.commit()
            except Exception as exc:
                conn.rollback()
                raise LoopError(PG_UNAVAILABLE, "postgres storage operation failed") from exc
            finally:
                cur.close()
        finally:
            conn.close()

    def migrate(self) -> None:
        """Apply the versioned, idempotent schema files."""
        statements = _migration_statements(self.migrations_dir)
        if not statements:
            raise LoopError(PG_MIGRATION_FAILED, "no migration statements found")
        # Use a dedicated transaction here: `session()` redacts every failure as
        # PG_UNAVAILABLE, which hides the real cause of a bad migration.
        conn = self._connect()
        try:
            cur = conn.cursor()
            try:
                try:
                    cur.execute(
                        "SELECT set_config('app.subject', %s, true)",
                        (current_subject.get() or self._subject,),
                    )
                except Exception as exc:
                    raise LoopError(PG_UNAVAILABLE, "postgres storage operation failed") from exc
                for index, statement in enumerate(statements):
                    try:
                        cur.execute(statement)
                    except Exception as exc:
                        # Surface only the SQLSTATE and statement position;
                        # never the SQL text, DSN or driver diagnostics.
                        detail = {
                            "statement_index": index,
                            "sqlstate": getattr(
                                exc, "sqlstate", getattr(exc.__cause__, "sqlstate", "")
                            ),
                        }
                        raise LoopError(
                            PG_MIGRATION_FAILED,
                            f"migration statement {index} failed",
                            400,
                            detail,
                        ) from exc
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()
        finally:
            conn.close()

    def bundle(self) -> StorageBundle:
        return StorageBundle(
            knowledge=self.knowledge,
            graph=self.graph,
            events=self.events,
            notifier=self.notifier,
        )


class PostgresKnowledgeStore:
    def __init__(self, backend: PostgresBackend) -> None:
        self.backend = backend

    def put(self, doc: KnowledgeDoc) -> str:
        if not doc.id or not doc.type:
            raise LoopError(KNOWLEDGE_INVALID, "knowledge doc requires id and type")
        with self.backend.session() as (_, cur):
            cur.execute("SELECT version FROM loop_knowledge WHERE id = %s", (doc.id,))
            row = cur.fetchone()
            version = doc.version if row is None else int(row[0]) + 1
            cur.execute(
                """
                INSERT INTO loop_knowledge
                    (id, subject, type, title, body, sources, stale_after, version, citation_count)
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
                ON CONFLICT (subject, id) DO UPDATE SET
                    type = EXCLUDED.type, title = EXCLUDED.title, body = EXCLUDED.body,
                    sources = EXCLUDED.sources, stale_after = EXCLUDED.stale_after,
                    version = EXCLUDED.version
                """,
                (
                    doc.id,
                    current_subject.get() or self.backend._subject,
                    doc.type,
                    doc.title,
                    doc.body,
                    json.dumps(list(doc.sources)),
                    doc.stale_after,
                    version,
                    0,
                ),
            )
        return f"okf:/{doc.id}.md@{version}"

    def get(self, ref: str) -> KnowledgeDoc | None:
        with self.backend.session() as (_, cur):
            cur.execute(
                "SELECT id, type, title, body, sources, stale_after, version FROM loop_knowledge WHERE id = %s",
                (_doc_id(ref),),
            )
            row = cur.fetchone()
        return self._to_doc(row) if row is not None else None

    def query(self, text: str) -> list[Hit]:
        tokens = {t for t in text.lower().split() if t}
        hits: list[Hit] = []
        with self.backend.session() as (_, cur):
            cur.execute("SELECT id, type, title, body, sources, stale_after, version FROM loop_knowledge")
            for row in cur.fetchall():
                doc = self._to_doc(row)
                if doc is None:
                    continue
                haystack = f"{doc.title} {doc.body}".lower()
                score = sum(1 for token in tokens if token in haystack)
                if score:
                    hits.append(
                        Hit(
                            doc_id=doc.id,
                            score=float(score),
                            snippet=doc.body[:120],
                            citation=f"okf:/{doc.id}.md",
                        )
                    )
        hits.sort(key=lambda hit: (-hit.score, hit.doc_id))
        return hits

    def remove(self, doc_id: str) -> bool:
        with self.backend.session() as (_, cur):
            cur.execute("DELETE FROM loop_knowledge WHERE id = %s", (doc_id,))
            return cur.rowcount > 0

    def cite(self, ref: str) -> None:
        with self.backend.session() as (_, cur):
            cur.execute(
                "UPDATE loop_knowledge SET citation_count = citation_count + 1 WHERE id = %s",
                (_doc_id(ref),),
            )

    def citation_count(self, doc_id: str) -> int:
        with self.backend.session() as (_, cur):
            cur.execute("SELECT citation_count FROM loop_knowledge WHERE id = %s", (doc_id,))
            row = cur.fetchone()
        return int(row[0]) if row is not None else 0

    def stale(self) -> list[KnowledgeDoc]:
        with self.backend.session() as (_, cur):
            cur.execute(
                "SELECT id, type, title, body, sources, stale_after, version "
                "FROM loop_knowledge WHERE stale_after IS NOT NULL AND citation_count = 0"
            )
            rows = cur.fetchall()
        return [doc for row in rows if (doc := self._to_doc(row)) is not None]

    def all(self) -> tuple[KnowledgeDoc, ...]:
        with self.backend.session() as (_, cur):
            cur.execute("SELECT id, type, title, body, sources, stale_after, version FROM loop_knowledge")
            rows = cur.fetchall()
        return tuple(doc for row in rows if (doc := self._to_doc(row)) is not None)

    @staticmethod
    def _to_doc(row: Any) -> KnowledgeDoc | None:
        if row is None:
            return None
        sources = row[4]
        if isinstance(sources, str):
            sources = tuple(json.loads(sources))
        else:
            sources = tuple(sources or ())
        return KnowledgeDoc(
            id=row[0],
            type=row[1],
            title=row[2],
            body=row[3],
            sources=sources,
            stale_after=row[5],
            version=int(row[6]),
        )


class PostgresGraphStore:
    def __init__(self, backend: PostgresBackend) -> None:
        self.backend = backend

    def add_edge(self, edge: Edge) -> None:
        if not edge.source or not edge.relation or not edge.target:
            raise LoopError(GRAPH_INVALID, "graph edge requires source, relation and target")
        with self.backend.session() as (_, cur):
            cur.execute(
                """
                INSERT INTO loop_graph_edges (subject, source, relation, target)
                VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
                """,
                (
                    current_subject.get() or self.backend._subject,
                    edge.source,
                    edge.relation,
                    edge.target,
                ),
            )

    def query(self, source: str, relation: str) -> list[Edge]:
        with self.backend.session() as (_, cur):
            cur.execute(
                "SELECT source, relation, target FROM loop_graph_edges WHERE source = %s "
                "AND (%s = '' OR relation = %s)",
                (source, relation, relation),
            )
            rows = cur.fetchall()
        return [Edge(source=row[0], relation=row[1], target=row[2]) for row in rows]

    def neighbours(self, node: str) -> list[Edge]:
        with self.backend.session() as (_, cur):
            cur.execute(
                "SELECT source, relation, target FROM loop_graph_edges WHERE source = %s OR target = %s",
                (node, node),
            )
            rows = cur.fetchall()
        return [Edge(source=row[0], relation=row[1], target=row[2]) for row in rows]

    def all(self) -> tuple[Edge, ...]:
        with self.backend.session() as (_, cur):
            cur.execute("SELECT source, relation, target FROM loop_graph_edges")
            rows = cur.fetchall()
        return tuple(Edge(source=row[0], relation=row[1], target=row[2]) for row in rows)


class PostgresEventSource:
    def __init__(self, backend: PostgresBackend) -> None:
        self.backend = backend

    def publish(self, event: dict) -> None:
        with self.backend.session() as (_, cur):
            cur.execute(
                "INSERT INTO loop_events (subject, payload) VALUES (%s, %s::jsonb)",
                (current_subject.get() or self.backend._subject, json.dumps(dict(event))),
            )

    def recent(self, limit: int = 50) -> list[dict]:
        if limit <= 0:
            return []
        with self.backend.session() as (_, cur):
            cur.execute(
                "SELECT payload FROM loop_events ORDER BY seq DESC LIMIT %s", (limit,)
            )
            rows = cur.fetchall()
        result: list[dict] = []
        for row in reversed(rows):
            payload = row[0]
            result.append(json.loads(payload) if isinstance(payload, str) else dict(payload))
        return result


class PostgresNotifier:
    def __init__(self, backend: PostgresBackend) -> None:
        self.backend = backend

    def send(self, channel: str, message: str) -> bool:
        if not channel or not message:
            return False
        with self.backend.session() as (_, cur):
            cur.execute(
                "INSERT INTO loop_notifications (subject, channel) VALUES (%s, %s)",
                (current_subject.get() or self.backend._subject, channel),
            )
        return True

    def delivered(self) -> tuple[str, ...]:
        with self.backend.session() as (_, cur):
            cur.execute("SELECT channel FROM loop_notifications")
            rows = cur.fetchall()
        return tuple(row[0] for row in rows)
