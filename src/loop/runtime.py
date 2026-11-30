"""Runtime assembly: wire the four-layer components into a startable Runtime."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

from .a2a import AgentCard, Orchestrator, SpecialistAgent, orchestrator_card, specialist_card
from .a2ui import ALLOWED_COMPONENTS
from .audit import AuditLog
from .components import AdapterHub, GraphQuery, InspectionService, KnowledgeLoop, Ledger, NotifyHub
from .config import Settings, load_settings
from .contracts import AIAnswerEnvelope, StorageBundle
from .contracts.backends import build_storage
from .contracts.storage import SERVICE_SUBJECT
from .gates import GateDecisionStore
from .harness import ExperienceIndexer, HarnessEngine, HarnessStore, MockExecutor, build_provider
from .mcp import Guard, new_tunnel_token
from .oauth import DevAuthProvider, RevocationRegistry, TokenVerifier
from .plugins import PluginRegistry
from .session import PendingStore, SessionStore
from .tailcat import TailcatTunnel, TunnelSpec, load_allowed_peers, require
from .tailcat.tunnel import NODEKEY_PATTERN

log = logging.getLogger(__name__)


def _tailcat_binary(settings: Settings) -> str | None:
    """Run the real version gate; LOOP_ALLOW_INSECURE_TUNNEL=1 forces loopback."""
    if settings.allow_insecure_tunnel:
        log.warning("Explicit insecure tunnel requested; skipping the real tailcat binary")
        return None
    return require(settings)


@dataclass
class Runtime:
    settings: Settings
    audit: AuditLog
    verifier: TokenVerifier
    dev_provider: DevAuthProvider | None
    sessions: SessionStore
    pending: PendingStore
    gates: GateDecisionStore
    guard: Guard
    tunnel: TailcatTunnel
    orchestrator: Orchestrator
    specialist: SpecialistAgent
    orchestrator_card: AgentCard
    specialist_card: AgentCard
    tunnel_token: str
    allowed_peers: list[str]
    started_at: float

    # Platform: contracts + components + plugin registry
    storage: StorageBundle | None = None
    storage_backend: str = "memory"
    plugins: PluginRegistry | None = None
    ledger: Ledger | None = None
    knowledge: KnowledgeLoop | None = None
    graph: GraphQuery | None = None
    notify: NotifyHub | None = None
    inspections: InspectionService | None = None
    answers: dict[str, AIAnswerEnvelope] | None = None
    adapters: AdapterHub | None = None
    harness_store: HarnessStore | None = None
    harness_engine: HarnessEngine | None = None

    # ---- construction ----
    @classmethod
    def build(cls, settings: Settings | None = None) -> "Runtime":
        settings = settings or load_settings()
        audit = AuditLog(settings.audit_path)

        peers = list(load_allowed_peers(settings.allowed_peers_file))
        # The insecure loopback gate uses short demo peer names; real tailcat only
        # accepts nodekeys in `serve --allow`. Never inject an invalid default into
        # a real allowlist, or startup fails even when the file has valid nodekeys.
        if settings.allow_insecure_tunnel or NODEKEY_PATTERN.fullmatch(settings.agent_peer_key):
            if settings.agent_peer_key not in peers:
                peers.append(settings.agent_peer_key)

        revoked = RevocationRegistry()
        dev_provider: DevAuthProvider | None = None
        if settings.is_dev_auth:
            dev_provider = DevAuthProvider(issuer=settings.issuer, audience=settings.audience)
            verifier = TokenVerifier(
                issuer=settings.issuer,
                audience=settings.audience,
                keys_loader=dev_provider.keys,
                revoked=revoked,
                leeway=settings.token_leeway,
            )
            log.info("Auth mode: dev (in-process signing + local verification; lost on restart)")
        else:
            verifier = TokenVerifier(
                issuer=settings.issuer,
                audience=settings.audience,
                jwks_uri=settings.jwks_uri,
                revoked=revoked,
                leeway=settings.token_leeway,
            )
            log.info("Auth mode: keycloak (%s)", settings.issuer)

        guard = Guard(verifier, peers, audit=audit, required_scope=settings.required_scope)
        tunnel_token = settings.tunnel_token or new_tunnel_token()

        spec = TunnelSpec(
            address=os.environ.get("LOOP_TC_ADDRESS", ""),
            allowed_peers=tuple(peers),
            psk_env=settings.psk_env,
            local_port=settings.tc_port,
            upstream_host="127.0.0.1",
            upstream_port=settings.mcp_port,
            address_file=os.environ.get("LOOP_TC_ADDRESS_FILE", "./keys/tailcat.addr"),
        )
        tunnel = TailcatTunnel(
            spec,
            binary_path=_tailcat_binary(settings),
            allow_insecure=settings.allow_insecure_tunnel,
            psk_value=os.environ.get(settings.psk_env, ""),
            pid_file=settings.tailcat_pid_file,
        )

        expert_card = specialist_card()
        specialist = SpecialistAgent(
            expert_card,
            mcp_url=f"http://127.0.0.1:{settings.tc_port}/mcp",
            peer_key=settings.agent_peer_key,
            tunnel_token=tunnel_token,
        )
        storage, backend_name = build_storage(settings, subject=SERVICE_SUBJECT)
        harness_store: HarnessStore | None = None
        harness_engine: HarnessEngine | None = None
        if settings.harness_enabled:
            harness_store = HarnessStore(settings.harness_dir, max_chars=settings.harness_max_chars)
            key_value = (
                os.environ.get(settings.harness_llm_key_env, "")
                if settings.harness_llm_provider == "openai"
                else ""
            )
            provider = build_provider(
                provider=settings.harness_llm_provider,
                model=settings.harness_llm_model,
                base_url=settings.harness_llm_base_url,
                api_key=key_value,
                allowed_hosts=frozenset(settings.harness_llm_allowed_hosts),
                timeout=settings.harness_llm_timeout,
            )
            harness_engine = HarnessEngine(
                store=harness_store,
                provider=provider,
                executor=MockExecutor(),
                audit=audit,
                indexer=ExperienceIndexer(storage.knowledge, storage.graph, storage.events),
                max_chars=settings.harness_max_chars,
            )
        plugin_registry = PluginRegistry(
            allowed_scopes=frozenset(settings.oauth_scopes),
            audit=audit,
        )
        ledger = Ledger(kinds=("compute", "network", "storage", "security", "business", "gpu", "rack", "queue"), audit=audit)
        knowledge = KnowledgeLoop(storage.knowledge)
        graph = GraphQuery(storage.graph)
        notify = NotifyHub(storage.notifier, kinds=("slack", "teams", "telegram", "sms", "dingtalk", "wecom"))
        inspections = InspectionService(events=storage.events, audit=audit)
        from .verticals.integrations.adapters import build_hub

        adapters = build_hub(
            egress_allowed_hosts=settings.egress_allowed_hosts,
            timeout=settings.adapter_timeout,
        )

        conductor_card = orchestrator_card()
        gates = GateDecisionStore(audit=audit.record)
        orchestrator = Orchestrator(
            card=conductor_card,
            specialist=specialist,
            specialist_card=expert_card,
            audit=audit,
            gate_store=gates,
        )

        runtime = cls(
            settings=settings,
            audit=audit,
            verifier=verifier,
            dev_provider=dev_provider,
            sessions=SessionStore(),
            pending=PendingStore(),
            gates=gates,
            guard=guard,
            tunnel=tunnel,
            orchestrator=orchestrator,
            specialist=specialist,
            orchestrator_card=conductor_card,
            specialist_card=expert_card,
            tunnel_token=tunnel_token,
            allowed_peers=peers,
            started_at=time.time(),
            storage=storage,
            storage_backend=backend_name,
            plugins=plugin_registry,
            ledger=ledger,
            knowledge=knowledge,
            graph=graph,
            notify=notify,
            inspections=inspections,
            answers={},
            adapters=adapters,
            harness_store=harness_store,
            harness_engine=harness_engine,
        )

        # Late-bound hooks avoid an import cycle (app_platform imports Runtime).
        from .app_platform import dispatch_plugin, put_answer, resolve_card

        orchestrator.skill_resolver = lambda intent: resolve_card(runtime)
        orchestrator.plugin_dispatch = dispatch_plugin
        orchestrator.answer_sink = lambda answer: put_answer(runtime, answer)

        # A plugin pack is opt-in: default runtime keeps the same registry size and
        # default dispatch, so offline tests and the e2e selector contract are unchanged.
        if settings.plugin_pack == "integrations":
            from .verticals.integrations import install as install_integrations

            install_integrations(runtime)
            for plugin in plugin_registry.all():
                for alias in plugin.skills()[:1]:
                    plugin_registry.load(alias.id)
        return runtime

    # ---- lifecycle ----
    def start_tunnel(self) -> str:
        return self.tunnel.start()

    def stop_tunnel(self) -> None:
        self.tunnel.close()

    # ---- network-gate allow-list maintenance ----
    def set_peers(self, peers: list[str]) -> None:
        self.allowed_peers = list(peers)
        self.guard.set_allowed_peers(peers)
        self.tunnel.set_allowed_peers(peers)
        target = Path(self.settings.allowed_peers_file)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(peers) + "\n", encoding="utf-8")

    def remove_peer(self, peer: str) -> tuple[str, ...]:
        remaining = [item for item in self.allowed_peers if item != peer]
        self.set_peers(remaining)
        return tuple(remaining)

    def reload_peers(self) -> tuple[str, ...]:
        peers = list(load_allowed_peers(self.settings.allowed_peers_file))
        self.allowed_peers = peers
        self.guard.set_allowed_peers(peers)
        self.tunnel.set_allowed_peers(peers)
        return tuple(peers)

    # ---- observability ----
    @property
    def mcp_url(self) -> str:
        return f"http://127.0.0.1:{self.settings.tc_port}/mcp"

    def layer_health(self) -> dict[str, object]:
        return {
            "auth": {
                "ok": self.dev_provider is not None or bool(self.settings.jwks_uri),
                "mode": self.settings.auth_mode,
            },
            "network": {"ok": self.tunnel.health(), **self.tunnel.status()},
            "orchestration": {
                "ok": bool(self.orchestrator_card.skills),
                "agent": self.orchestrator_card.name,
                "skills": [skill.id for skill in self.orchestrator_card.skills],
            },
            "a2ui": {"ok": True, "components": list(ALLOWED_COMPONENTS)},
            "mcp": {
                "ok": True,
                "allowed_peers": len(self.guard.allowed_peers),
                "required_scope": self.settings.required_scope,
            },
            "contracts": {
                "ok": self.storage is not None,
                "schema_version": "1.0",
                "storage": {"backend": self.storage_backend},
            },
            "components": {
                "ok": all(x is not None for x in (self.ledger, self.knowledge, self.graph, self.notify)),
                "names": ["workflow", "envelope", "ledger", "report", "inspection", "knowledge", "graph", "rag", "notify"],
            },
            "plugins": {
                "ok": self.plugins is not None,
                "registered": len(self.plugins.all()) if self.plugins else 0,
            },
            "adapters": {
                "ok": self.adapters is not None,
                "kinds": sorted(self.adapters._specs) if self.adapters else [],
                "egress_hosts": len(self.adapters.egress_allowed_hosts) if self.adapters else 0,
            },
        }
