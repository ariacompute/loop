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
