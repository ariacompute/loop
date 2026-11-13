"""The single entry point for two-gate verification.

Semantics (AND):
  allowed = network_gate AND auth_gate
  - network_gate: the requesting peer's public key is in the tailcat `--allow` allow-list
  - auth_gate: carries a valid, unrevoked access token with the required scope

This function is the only place in the repo allowed to make this decision, to avoid logic sprawl.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from ..audit import AuditLog, redact
from ..errors import (
    NO_PEER,
    PEER_NOT_ALLOWED,
    SCOPE_DENIED,
    LoopError,
)
from ..oauth.verifier import TokenVerifier


@dataclass(frozen=True)
class GuardResult:
    allowed: bool
    network_gate: bool
    auth_gate: bool
    reason_code: str
    scopes: tuple[str, ...] = ()
    subject: str = ""
    peer: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "network_gate": self.network_gate,
            "auth_gate": self.auth_gate,
            "reason_code": self.reason_code,
            "scopes": list(self.scopes),
            "subject": self.subject,
            "peer": self.peer,
        }


class Guard:
    def __init__(
        self,
        verifier: TokenVerifier,
        allowed_peers: Iterable[str] = (),
        *,
        audit: AuditLog | None = None,
        required_scope: str = "mcp:read",
    ) -> None:
        self._verifier = verifier
        self._allowed = set(allowed_peers)
        self._audit = audit
        self.required_scope = required_scope

    def set_allowed_peers(self, peers: Iterable[str]) -> None:
        self._allowed = set(peers)

    @property
    def allowed_peers(self) -> tuple[str, ...]:
        return tuple(sorted(self._allowed))

    async def verify_request(
        self,
        peer_pubkey: str | None,
        bearer_token: str | None,
        required_scope: str | None = None,
    ) -> GuardResult:
        scope = required_scope or self.required_scope
        peer_subject = redact(peer_pubkey, "peer")
        token_subject = redact(bearer_token, "token")

        # ---- network gate ----
        if not peer_pubkey:
            result = GuardResult(False, False, False, NO_PEER, peer=peer_subject)
            self._record(result, scope, token_subject)
            return result
        if peer_pubkey not in self._allowed:
            result = GuardResult(False, False, False, PEER_NOT_ALLOWED, peer=peer_subject)
            self._record(result, scope, token_subject)
            return result

        # ---- auth gate ----
        try:
            claims = await self._verifier.verify(bearer_token, scope)
        except LoopError as exc:
            reason = exc.code if exc.code != SCOPE_DENIED else SCOPE_DENIED
            result = GuardResult(
                False,
                network_gate=True,
                auth_gate=False,
                reason_code=reason,
                peer=peer_subject,
            )
            self._record(result, scope, token_subject, error=str(exc))
            return result

        result = GuardResult(
            allowed=True,
            network_gate=True,
            auth_gate=True,
            reason_code="OK",
            scopes=claims.scopes,
            subject=claims.subject,
            peer=peer_subject,
        )
        self._record(result, scope, token_subject)
        return result

    def _record(
        self,
        result: GuardResult,
        scope: str,
        token_subject: str,
        error: str | None = None,
    ) -> None:
        if self._audit is None:
            return
        detail: dict[str, object] = {
            "network_gate": result.network_gate,
            "auth_gate": result.auth_gate,
            "required_scope": scope,
            "token": token_subject,
        }
        if error:
            detail["error"] = error
        self._audit.record(
            layer="mcp",
            action="guard_check",
            decision="allow" if result.allowed else "deny",
            subject=result.peer,
            reason_code=result.reason_code,
            detail=detail,
        )


async def verify_request(
    peer_pubkey: str | None,
    bearer_token: str | None,
    required_scope: str,
    *,
    verifier: TokenVerifier,
    allowed_peers: Iterable[str],
    audit: AuditLog | None = None,
) -> GuardResult:
    """Contract function: a one-shot entry point with behavior identical to Guard."""
    guard = Guard(verifier, allowed_peers, audit=audit, required_scope=required_scope)
    return await guard.verify_request(peer_pubkey, bearer_token, required_scope)
