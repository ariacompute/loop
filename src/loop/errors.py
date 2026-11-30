"""Unified error codes and outward-facing messages.

Constraints: error messages must be actionable and must not contain plaintext tokens,
PSKs, or public keys.
"""

from __future__ import annotations

from typing import Any


class LoopError(Exception):
    """Exception carrying a structured error code, converted uniformly by the HTTP layer."""

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int = 400,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.detail = detail or {}

    def to_payload(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "detail": self.detail}

    def __str__(self) -> str:  # pragma: no cover - convenient for logs
        return f"[{self.code}] {self.message}"


def safe_exception_detail(exc: BaseException, fallback: str) -> str:
    """Return a stable outward-facing detail; never expose an exception class name."""
    # Exception identity varies with transport/library versions and must not leak
    # into HTTP bodies, AG-UI events, audit details or UI text.
    del exc
    return fallback


# ---- Error code constants (aligned with audit reason_code) ----
NO_PEER = "NO_PEER"
PEER_NOT_ALLOWED = "PEER_NOT_ALLOWED"
NO_TOKEN = "NO_TOKEN"
BAD_SIGNATURE = "BAD_SIGNATURE"
TOKEN_EXPIRED = "TOKEN_EXPIRED"
WRONG_ISSUER = "WRONG_ISSUER"
WRONG_AUDIENCE = "WRONG_AUDIENCE"
SCOPE_DENIED = "SCOPE_DENIED"
TOKEN_REVOKED = "TOKEN_REVOKED"
NONCE_MISMATCH = "NONCE_MISMATCH"
CAPABILITY_DENIED = "CAPABILITY_DENIED"
SCHEMA_INVALID = "SCHEMA_INVALID"
UNKNOWN_COMPONENT = "UNKNOWN_COMPONENT"
SEQ_INVALID = "SEQ_INVALID"
SURFACE_INVALID = "SURFACE_INVALID"
BINDING_INVALID = "BINDING_INVALID"
CONFIG_INVALID = "CONFIG_INVALID"
TAILCAT_MISSING = "TAILCAT_MISSING"
TAILCAT_VERSION_MISMATCH = "TAILCAT_VERSION_MISMATCH"
SESSION_MISSING = "SESSION_MISSING"

# ---- Storage backends ----
STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"
PG_UNAVAILABLE = "PG_UNAVAILABLE"
PG_MIGRATION_FAILED = "PG_MIGRATION_FAILED"
AGENTMEM_UNAVAILABLE = "AGENTMEM_UNAVAILABLE"

# ---- External system adapters ----
ADAPTER_UNAVAILABLE = "ADAPTER_UNAVAILABLE"
EGRESS_DENIED = "EGRESS_DENIED"
ADAPTER_CONFIG_INVALID = "ADAPTER_CONFIG_INVALID"

# ---- Platform contracts / components / plugins ----
ENVELOPE_INVALID = "ENVELOPE_INVALID"
GATE_REQUIRED = "GATE_REQUIRED"
GATE_REJECTED = "GATE_REJECTED"
PLUGIN_INVALID = "PLUGIN_INVALID"
PLUGIN_NOT_FOUND = "PLUGIN_NOT_FOUND"
PLUGIN_UNLOADED = "PLUGIN_UNLOADED"
LEDGER_INVALID = "LEDGER_INVALID"
REPORT_INVALID = "REPORT_INVALID"
INSPECTION_INVALID = "INSPECTION_INVALID"
KNOWLEDGE_INVALID = "KNOWLEDGE_INVALID"
GRAPH_INVALID = "GRAPH_INVALID"

# ---- Harness self-optimization ----
HARNESS_INVALID = "HARNESS_INVALID"
HARNESS_NOT_FOUND = "HARNESS_NOT_FOUND"
HARNESS_PATCH_REJECTED = "HARNESS_PATCH_REJECTED"
HARNESS_EVAL_INVALID = "HARNESS_EVAL_INVALID"
HARNESS_LLM_UNAVAILABLE = "HARNESS_LLM_UNAVAILABLE"
HARNESS_RUN_NOT_FOUND = "HARNESS_RUN_NOT_FOUND"

# ---- Registered reason codes used by protocol adapters and internal states ----
AUTH_REJECTED = "AUTH_REJECTED"
STATE_MISMATCH = "STATE_MISMATCH"
NO_CODE = "NO_CODE"
AUTH_BAD_RESPONSE = "AUTH_BAD_RESPONSE"
AUTH_UPSTREAM_ERROR = "AUTH_UPSTREAM_ERROR"
INVALID_TOKEN_RESPONSE = "INVALID_TOKEN_RESPONSE"
MCP_METHOD_INVALID = "MCP_METHOD_INVALID"
MCP_BAD_RESPONSE = "MCP_BAD_RESPONSE"
MCP_ERROR = "MCP_ERROR"
MCP_HTTP_ERROR = "MCP_HTTP_ERROR"
MCP_UNREACHABLE = "MCP_UNREACHABLE"
BAD_ADDRESS = "BAD_ADDRESS"
INTERNAL_ERROR = "INTERNAL_ERROR"
INTERNAL = "INTERNAL"
GATE_PENDING = "GATE_PENDING"
NO_GAIN = "NO_GAIN"
ADAPTER_UNKNOWN = "ADAPTER_UNKNOWN"
PLUGIN_RESULT_INVALID = "PLUGIN_RESULT_INVALID"

# ---- A2UI host-boundary细分（fail-closed，原因可判定） ----
A2UI_PAYLOAD_TOO_LARGE = "A2UI_PAYLOAD_TOO_LARGE"
A2UI_COMPONENT_LIMIT = "A2UI_COMPONENT_LIMIT"
A2UI_UNSAFE_KEY = "A2UI_UNSAFE_KEY"
A2UI_UNKNOWN_COMPONENT = "A2UI_UNKNOWN_COMPONENT"
