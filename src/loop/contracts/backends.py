"""Backend factory: select the storage implementation once at runtime assembly.

Memory is the default so offline tests and the local demo never need Postgres or
agentmem. Production backends are explicit and fail closed when their credentials
are missing.
"""

from __future__ import annotations

import os
from typing import Any, Mapping

from ..config import Settings
from ..errors import CONFIG_INVALID, LoopError
from .storage import (
    BACKEND_AGENTMEM,
    BACKEND_MEMORY,
    BACKEND_POSTGRES,
    InMemoryEventSource,
    InMemoryNotifier,
    MemoryStorage,
    StorageBundle,
)


def build_storage(
    settings: Settings,
    subject: str,
    *,
    env: Mapping[str, str] | None = None,
    connection_factory: Any = None,
    transport: Any = None,
) -> tuple[StorageBundle, str]:
    """Return ``(bundle, backend_name)`` for the configured backend."""
    environ: Mapping[str, str] = os.environ if env is None else env
    backend = settings.storage_backend

    if backend == BACKEND_MEMORY:
        return MemoryStorage(), BACKEND_MEMORY

    if backend == BACKEND_POSTGRES:
        dsn = environ.get(settings.pg_dsn_env, "")
        if not dsn:
            raise LoopError(
                CONFIG_INVALID,
                f"Storage backend postgres requires env var {settings.pg_dsn_env}",
                500,
            )
        from .postgres import PostgresBackend

        store = PostgresBackend(
            dsn=dsn,
            subject=subject,
            schema=settings.pg_schema,
            migrations_dir=settings.pg_migrations_dir,
            connection_factory=connection_factory,
        )
        store.migrate()
        return store.bundle(), BACKEND_POSTGRES

    if backend == BACKEND_AGENTMEM:
        token = environ.get(settings.agentmem_token_env, "")
        if not token:
            raise LoopError(
                CONFIG_INVALID,
                f"Storage backend agentmem requires env var {settings.agentmem_token_env}",
                500,
            )
        from .agentmem import AgentMemClient, AgentMemGraphStore, AgentMemKnowledgeStore

        client = AgentMemClient(
            base_url=settings.agentmem_base_url,
            token=token,
            timeout=settings.agentmem_timeout,
            transport=transport,
        )
        return (
            StorageBundle(
                knowledge=AgentMemKnowledgeStore(client, top_k=settings.agentmem_top_k),
                graph=AgentMemGraphStore(client, top_k=settings.agentmem_top_k),
                events=InMemoryEventSource(),
                notifier=InMemoryNotifier(),
            ),
            BACKEND_AGENTMEM,
        )

    raise LoopError(
        CONFIG_INVALID, f"Unsupported storage backend {backend!r}", 500
    )
