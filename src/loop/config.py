"""集中配置。

硬性约定：
- 只从环境变量读取，启动时一次性校验，禁止运行期散落读取。
- 凭据只以「环境变量名」出现，绝不在配置对象里保存明文。
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from .errors import CONFIG_INVALID, LoopError

DEFAULT_SCOPES = ("mcp:read",)
RESOURCE_SCOPE = "mcp:read"
WRITE_SCOPE = "mcp:write"


def _get(env: Mapping[str, str], name: str, default: str | None = None) -> str:
    value = env.get(name, default)
    if value is None or value == "":
        raise LoopError(CONFIG_INVALID, f"缺少必需环境变量 {name}，请参考 .env.example", 500)
    return value


def _get_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name, str(default))
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise LoopError(
            CONFIG_INVALID, f"环境变量 {name} 必须是整数，当前为 {raw!r}", 500
        ) from exc


def _get_bool(env: Mapping[str, str], name: str, default: bool = False) -> bool:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_scopes(raw: str) -> tuple[str, ...]:
    scopes = tuple(s for s in raw.replace(",", " ").split() if s)
    if not scopes:
        raise LoopError(CONFIG_INVALID, "LOOP_OAUTH_SCOPES 不能为空", 500)
    return scopes


@dataclass(frozen=True)
class Settings:
    # 授权层
    kc_url: str
    kc_realm: str
    oauth_client_id: str
    oauth_scopes: tuple[str, ...]
    redirect_uri: str
    auth_mode: str  # keycloak | dev

    # 网络层
    tailcat_bin: str
    tailcat_ref: str
    tailcat_version_prefix: str
    psk_env: str
    allowed_peers_file: str
    tc_port: int

    # 监听地址与端口
    # 默认仅回环：本机演示不对外暴露；容器内由 LOOP_HOST=0.0.0.0 显式放开。
    host: str
    api_port: int
    web_port: int
    mcp_port: int
    audit_path: str
    log_level: str
    allow_insecure_tunnel: bool

    # 身份与前端来源
    agent_peer_key: str
    web_origin: str
    tunnel_token: str | None

    # ---- 派生端点 ----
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
    """从环境变量构造配置；缺项或冲突直接抛出 LoopError。"""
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
        tailcat_ref=env.get("LOOP_TAILCAT_REF", "pin-in-runbook"),
        tailcat_version_prefix=env.get("LOOP_TAILCAT_VERSION_PREFIX", "tailcat"),
        psk_env=env.get("LOOP_PSK_ENV", "LOOP_TAILCAT_PSK"),
        allowed_peers_file=env.get("LOOP_ALLOWED_PEERS_FILE", "./keys/allowed_peers.txt"),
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
    )

    _validate(settings)
    return settings


def _validate(settings: Settings) -> None:
    ports = {
        "LOOP_API_PORT": settings.api_port,
        "LOOP_WEB_PORT": settings.web_port,
        "LOOP_MCP_PORT": settings.mcp_port,
        "LOOP_TC_PORT": settings.tc_port,
    }
    seen: dict[int, str] = {}
    for name, port in ports.items():
        if not (1 <= port <= 65535):
            raise LoopError(CONFIG_INVALID, f"{name} 端口越界：{port}", 500)
        if port in seen:
            raise LoopError(
                CONFIG_INVALID, f"端口冲突：{name} 与 {seen[port]} 都使用 {port}", 500
            )
        seen[port] = name

    try:
        ipaddress.ip_address(settings.host)
    except ValueError as exc:
        raise LoopError(
            CONFIG_INVALID,
            f"LOOP_HOST 必须是 IP 地址，当前为 {settings.host!r}（本机演示保持 127.0.0.1）",
            500,
        ) from exc

    if settings.auth_mode not in {"keycloak", "dev"}:
        raise LoopError(
            CONFIG_INVALID, f"LOOP_AUTH_MODE 只能是 keycloak 或 dev，当前 {settings.auth_mode!r}", 500
        )
    if settings.tc_port == settings.mcp_port:
        raise LoopError(CONFIG_INVALID, "tailcat 本地端口不能与 MCP 端口相同", 500)


_DOTENV_LOADED = False


def _load_dotenv_once() -> None:
    """若存在 .env 则加载；不覆盖已有环境变量。"""
    global _DOTENV_LOADED
    if _DOTENV_LOADED:
        return
    _DOTENV_LOADED = True
    try:
        from dotenv import load_dotenv  # type: ignore
    except Exception:  # pragma: no cover - dotenv 可选
        return
    for candidate in (Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"):
        if candidate.exists():
            load_dotenv(candidate, override=False)
            break
