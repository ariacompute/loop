"""Centralized configuration.

Hard conventions:
- Read only from environment variables, validated once at startup; no scattered
  runtime reads.
- Credentials appear only as "environment variable names"; plaintext is never stored
  in the config object.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from .errors import CONFIG_INVALID, LoopError

DEFAULT_SCOPES = ("openid", "mcp:read")
RESOURCE_SCOPE = "mcp:read"
WRITE_SCOPE = "mcp:write"


def _get(env: Mapping[str, str], name: str, default: str | None = None) -> str:
    value = env.get(name, default)
    if value is None or value == "":
        raise LoopError(CONFIG_INVALID, f"Missing required env var {name}; see .env.example", 500)
    return value


def _get_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name, str(default))
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise LoopError(
            CONFIG_INVALID, f"Env var {name} must be an integer, got {raw!r}", 500
        ) from exc


def _get_float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(name, str(default))
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise LoopError(
            CONFIG_INVALID, f"Env var {name} must be a number, got {raw!r}", 500
        ) from exc


def _get_bool(env: Mapping[str, str], name: str, default: bool = False) -> bool:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_scopes(raw: str) -> tuple[str, ...]:
    scopes = tuple(s for s in raw.replace(",", " ").split() if s)
    if not scopes:
        raise LoopError(CONFIG_INVALID, "LOOP_OAUTH_SCOPES must not be empty", 500)
    return scopes


def _parse_hosts(raw: str) -> tuple[str, ...]:
    hosts = tuple(s.strip().lower() for s in raw.replace(",", " ").split() if s)
    if any(not h or any(c in h for c in ":/@") for h in hosts):
        raise LoopError(CONFIG_INVALID, "LOOP_EGRESS_ALLOWED_HOSTS entries must be bare hostnames", 500)
    return hosts


@dataclass(frozen=True)
class Settings:
    # Auth layer
    kc_url: str
    kc_realm: str
    oauth_client_id: str
    oauth_scopes: tuple[str, ...]
    redirect_uri: str
    auth_mode: str  # keycloak | dev

    # Network layer
    tailcat_bin: str
    tailcat_ref: str
    tailcat_version_prefix: str
    psk_env: str
    allowed_peers_file: str
    tc_port: int
    tailcat_pid_file: str

    # Listen address and ports
    # Loopback only by default: local demo is not exposed; inside a container LOOP_HOST=0.0.0.0 opens it explicitly.
    host: str
    api_port: int
    web_port: int
    mcp_port: int
    audit_path: str
    log_level: str
    allow_insecure_tunnel: bool

    # Identity and front-end origin
    agent_peer_key: str
    web_origin: str
    tunnel_token: str | None
    token_leeway: int = 0

    # Platform: plugin discovery dir + independent 3D screen port
    plugins_dir: str = "./plugins"
    screen_port: int = 4173
    plugin_pack: str = ""

    # External system adapters (GC-13): URL/Bearer values stay in env vars; only names here.
    egress_allowed_hosts: tuple[str, ...] = ()
    adapter_timeout: float = 5.0

    # Storage backends. DSN/token are referenced by ENV VAR NAME only; never stored here.
    storage_backend: str = "memory"
    pg_dsn_env: str = "LOOP_PG_DSN"
    pg_migrations_dir: str = "./migrations"
    agentmem_base_url: str = "http://127.0.0.1:8080"
    agentmem_token_env: str = "LOOP_AGENTMEM_TOKEN"
    agentmem_timeout: float = 5.0
    agentmem_top_k: int = 20

    # Harness self-optimization. Credentials stay as environment variable names.
    harness_enabled: bool = True
    harness_dir: str = "./harness"
    harness_k: int = 1
    harness_mode: str = "parallel"
    harness_rounds: int = 1
    harness_threshold: float = 0.01
    harness_min_valid_ratio: float = 0.8
    harness_max_metric_drop: float = 0.05
    harness_max_chars: int = 50_000
    harness_max_concurrency: int = 4
    harness_auto_approve: bool = False
    harness_llm_provider: str = "mock"
    harness_llm_base_url: str = ""
    harness_llm_model: str = ""
    harness_llm_key_env: str = "LOOP_HARNESS_LLM_KEY"
    harness_llm_allowed_hosts: tuple[str, ...] = ()
    harness_llm_timeout: float = 10.0

    # ---- Derived endpoints ----
    @property
    def issuer(self) -> str:
        return f"{self.kc_url.rstrip('/')}/realms/{self.kc_realm}"

    @property
    def jwks_uri(self) -> str:
        return f"{self.issuer}/protocol/openid-connect/certs"

    @property
    def authorization_endpoint(self) -> str:
        return f"{self.issuer}/protocol/openid-connect/auth"

    @property
    def token_endpoint(self) -> str:
        return f"{self.issuer}/protocol/openid-connect/token"

    @property
    def revoke_endpoint(self) -> str:
        return f"{self.issuer}/protocol/openid-connect/revoke"

    @property
    def required_scope(self) -> str:
        return RESOURCE_SCOPE

    @property
    def audience(self) -> str:
        return self.oauth_client_id

    @property
    def api_base(self) -> str:
        return f"http://127.0.0.1:{self.api_port}"

    @property
    def is_dev_auth(self) -> bool:
        return self.auth_mode == "dev"


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build config from environment variables; missing or conflicting values raise LoopError."""
    if env is None:
        _load_dotenv_once()
        env = os.environ

    settings = Settings(
        kc_url=env.get("LOOP_KC_URL", "http://127.0.0.1:8081"),
        kc_realm=env.get("LOOP_KC_REALM", "loop"),
        oauth_client_id=env.get("LOOP_OAUTH_CLIENT_ID", "loop-agent"),
        oauth_scopes=_parse_scopes(env.get("LOOP_OAUTH_SCOPES", " ".join(DEFAULT_SCOPES))),
        redirect_uri=env.get("LOOP_OAUTH_REDIRECT_URI", "http://127.0.0.1:8000/callback"),
        auth_mode=env.get("LOOP_AUTH_MODE", "keycloak").strip().lower(),
        tailcat_bin=env.get("LOOP_TAILCAT_BIN", "./bin/tailcat"),
        tailcat_ref=env.get("LOOP_TAILCAT_REF", "v0.8.0"),
        tailcat_version_prefix=env.get("LOOP_TAILCAT_VERSION_PREFIX", "v0.8.0"),
        psk_env=env.get("LOOP_PSK_ENV", "LOOP_TAILCAT_PSK"),
        allowed_peers_file=env.get("LOOP_ALLOWED_PEERS_FILE", "./keys/allowed_peers.txt"),
        tailcat_pid_file=env.get("LOOP_TAILCAT_PID_FILE", "./artifacts/tailcat.pid"),
        host=env.get("LOOP_HOST", "127.0.0.1").strip(),
        tc_port=_get_int(env, "LOOP_TC_PORT", 9200),
        api_port=_get_int(env, "LOOP_API_PORT", 8000),
        web_port=_get_int(env, "LOOP_WEB_PORT", 5173),
        mcp_port=_get_int(env, "LOOP_MCP_PORT", 9100),
        audit_path=env.get("LOOP_AUDIT_PATH", "./artifacts/audit.jsonl"),
        log_level=env.get("LOOP_LOG_LEVEL", "INFO").upper(),
        allow_insecure_tunnel=_get_bool(env, "LOOP_ALLOW_INSECURE_TUNNEL", False),
        agent_peer_key=env.get("LOOP_AGENT_PEER_KEY", "peer-loop-agent-dev"),
        web_origin=env.get("LOOP_WEB_ORIGIN", f"http://127.0.0.1:{_get_int(env, 'LOOP_WEB_PORT', 5173)}"),
        tunnel_token=env.get("LOOP_TUNNEL_TOKEN") or None,
        token_leeway=_get_int(env, "LOOP_TOKEN_LEEWAY", 0),
        plugins_dir=env.get("LOOP_PLUGINS_DIR", "./plugins"),
        screen_port=_get_int(env, "LOOP_SCREEN_PORT", 4173),
        plugin_pack=env.get("LOOP_PLUGIN_PACK", "").strip().lower(),
        egress_allowed_hosts=_parse_hosts(env.get("LOOP_EGRESS_ALLOWED_HOSTS", "")),
        adapter_timeout=_get_float(env, "LOOP_ADAPTER_TIMEOUT", 5.0),
        storage_backend=env.get("LOOP_STORAGE_BACKEND", "memory").strip().lower(),
        pg_dsn_env=env.get("LOOP_PG_DSN_ENV", "LOOP_PG_DSN"),
        pg_migrations_dir=env.get("LOOP_PG_MIGRATIONS_DIR", "./migrations"),
        agentmem_base_url=env.get("LOOP_AGENTMEM_BASE_URL", "http://127.0.0.1:8080"),
        agentmem_token_env=env.get("LOOP_AGENTMEM_TOKEN_ENV", "LOOP_AGENTMEM_TOKEN"),
        agentmem_timeout=_get_float(env, "LOOP_AGENTMEM_TIMEOUT", 5.0),
        agentmem_top_k=_get_int(env, "LOOP_AGENTMEM_TOP_K", 20),
        harness_enabled=_get_bool(env, "LOOP_HARNESS_ENABLED", True),
        harness_dir=env.get("LOOP_HARNESS_DIR", "./harness"),
        harness_k=_get_int(env, "LOOP_HARNESS_K", 1),
        harness_mode=env.get("LOOP_HARNESS_MODE", "parallel").strip().lower(),
        harness_rounds=_get_int(env, "LOOP_HARNESS_ROUNDS", 1),
        harness_threshold=_get_float(env, "LOOP_HARNESS_THRESHOLD", 0.01),
        harness_min_valid_ratio=_get_float(env, "LOOP_HARNESS_MIN_VALID_RATIO", 0.8),
        harness_max_metric_drop=_get_float(env, "LOOP_HARNESS_MAX_METRIC_DROP", 0.05),
        harness_max_chars=_get_int(env, "LOOP_HARNESS_MAX_CHARS", 50_000),
        harness_max_concurrency=_get_int(env, "LOOP_HARNESS_MAX_CONCURRENCY", 4),
        harness_auto_approve=_get_bool(env, "LOOP_HARNESS_AUTO_APPROVE", False),
        harness_llm_provider=env.get("LOOP_HARNESS_LLM_PROVIDER", "mock").strip().lower(),
        harness_llm_base_url=env.get("LOOP_HARNESS_LLM_BASE_URL", ""),
        harness_llm_model=env.get("LOOP_HARNESS_LLM_MODEL", ""),
        harness_llm_key_env=env.get("LOOP_HARNESS_LLM_KEY_ENV", "LOOP_HARNESS_LLM_KEY"),
        harness_llm_allowed_hosts=_parse_hosts(env.get("LOOP_HARNESS_LLM_ALLOWED_HOSTS", "")),
        harness_llm_timeout=_get_float(env, "LOOP_HARNESS_LLM_TIMEOUT", 10.0),
    )

    _validate(settings, env)
    return settings


def _validate(settings: Settings, env: Mapping[str, str]) -> None:
    ports = {
        "LOOP_API_PORT": settings.api_port,
        "LOOP_WEB_PORT": settings.web_port,
        "LOOP_MCP_PORT": settings.mcp_port,
        "LOOP_TC_PORT": settings.tc_port,
    }
    seen: dict[int, str] = {}
    for name, port in ports.items():
        if not (1 <= port <= 65535):
            raise LoopError(CONFIG_INVALID, f"{name} port out of range: {port}", 500)
        if port in seen:
            raise LoopError(
                CONFIG_INVALID, f"Port conflict: {name} and {seen[port]} both use {port}", 500
            )
        seen[port] = name

    try:
        ipaddress.ip_address(settings.host)
    except ValueError as exc:
        raise LoopError(
            CONFIG_INVALID,
            f"LOOP_HOST must be an IP address, got {settings.host!r} (keep 127.0.0.1 for local demo)",
            500,
        ) from exc

    if settings.auth_mode not in {"keycloak", "dev"}:
        raise LoopError(
            CONFIG_INVALID, f"LOOP_AUTH_MODE must be keycloak or dev, got {settings.auth_mode!r}", 500
        )
    if not 0 <= settings.token_leeway <= 300:
        raise LoopError(CONFIG_INVALID, "LOOP_TOKEN_LEEWAY must be within 0..300 seconds", 500)

    from .contracts.storage import STORAGE_BACKENDS

    if settings.storage_backend not in STORAGE_BACKENDS:
        raise LoopError(
            CONFIG_INVALID,
            f"LOOP_STORAGE_BACKEND must be one of {STORAGE_BACKENDS}, got {settings.storage_backend!r}",
            500,
        )
    if not settings.pg_dsn_env or not settings.agentmem_token_env:
        raise LoopError(CONFIG_INVALID, "storage credential env names must not be empty", 500)
    if settings.agentmem_timeout <= 0:
        raise LoopError(CONFIG_INVALID, "LOOP_AGENTMEM_TIMEOUT must be positive", 500)
    if not 1 <= settings.agentmem_top_k <= 100:
        raise LoopError(CONFIG_INVALID, "LOOP_AGENTMEM_TOP_K must be between 1 and 100", 500)
    if settings.adapter_timeout <= 0:
        raise LoopError(CONFIG_INVALID, "LOOP_ADAPTER_TIMEOUT must be positive", 500)
    if settings.plugin_pack not in {"", "integrations"}:
        raise LoopError(CONFIG_INVALID, f"unknown LOOP_PLUGIN_PACK {settings.plugin_pack!r}", 500)

    # A configured outbound URL without an egress allowlist is a fail-closed startup error.
    from .components.adapters import ADAPTER_KINDS

    configured = any(env.get(f"LOOP_INT_{kind.upper()}_URL") for kind in ADAPTER_KINDS)
    if configured and not settings.egress_allowed_hosts:
        raise LoopError(
            CONFIG_INVALID,
            "LOOP_EGRESS_ALLOWED_HOSTS is required when an adapter URL is configured",
            500,
        )

    from .harness.engine import MODES
    from .harness.llm import PROVIDERS

    if not 1 <= settings.harness_k <= 5:
        raise LoopError(CONFIG_INVALID, "LOOP_HARNESS_K must be between 1 and 5", 500)
    if settings.harness_mode not in MODES:
        raise LoopError(CONFIG_INVALID, f"unknown LOOP_HARNESS_MODE {settings.harness_mode!r}", 500)
    if settings.harness_rounds < 1:
        raise LoopError(CONFIG_INVALID, "LOOP_HARNESS_ROUNDS must be positive", 500)
    if settings.harness_threshold < 0:
        raise LoopError(CONFIG_INVALID, "LOOP_HARNESS_THRESHOLD must not be negative", 500)
    if not 0 <= settings.harness_min_valid_ratio <= 1:
        raise LoopError(CONFIG_INVALID, "LOOP_HARNESS_MIN_VALID_RATIO must be within 0..1", 500)
    if settings.harness_max_metric_drop < 0:
        raise LoopError(CONFIG_INVALID, "LOOP_HARNESS_MAX_METRIC_DROP must not be negative", 500)
    if settings.harness_max_chars < 1:
        raise LoopError(CONFIG_INVALID, "LOOP_HARNESS_MAX_CHARS must be positive", 500)
    if settings.harness_max_concurrency < 1:
        raise LoopError(CONFIG_INVALID, "LOOP_HARNESS_MAX_CONCURRENCY must be positive", 500)
    if settings.harness_llm_timeout <= 0:
        raise LoopError(CONFIG_INVALID, "LOOP_HARNESS_LLM_TIMEOUT must be positive", 500)
    if settings.harness_llm_provider not in PROVIDERS:
        raise LoopError(
            CONFIG_INVALID,
            f"LOOP_HARNESS_LLM_PROVIDER must be one of {PROVIDERS}",
            500,
        )
    if settings.harness_llm_provider == "openai":
        if not settings.harness_llm_base_url or not settings.harness_llm_model:
            raise LoopError(
                CONFIG_INVALID,
                "OpenAI-compatible harness provider requires base URL and model",
                500,
            )
        if not settings.harness_llm_key_env or not settings.harness_llm_allowed_hosts:
            raise LoopError(
                CONFIG_INVALID,
                "OpenAI-compatible harness provider requires a credential env name and host allowlist",
                500,
            )


_DOTENV_LOADED = False


def _load_dotenv_once() -> None:
    """Load .env if present; does not override existing environment variables."""
    global _DOTENV_LOADED
    if _DOTENV_LOADED:
        return
    _DOTENV_LOADED = True
    try:
        from dotenv import load_dotenv  # type: ignore
    except Exception:  # pragma: no cover - dotenv is optional
        return
    for candidate in (Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"):
        if candidate.exists():
            load_dotenv(candidate, override=False)
            break
