"""PKCE (RFC 7636) and state/nonce utilities."""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass

MIN_VERIFIER_LEN = 43
MAX_VERIFIER_LEN = 128


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def generate_verifier(length: int = 64) -> str:
    if not (MIN_VERIFIER_LEN <= length <= MAX_VERIFIER_LEN):
        raise ValueError(
            f"code_verifier length must be between {MIN_VERIFIER_LEN}-{MAX_VERIFIER_LEN}"
        )
    # token_bytes guarantees enough entropy; truncate to the target length
    return b64url(secrets.token_bytes(length))[:length]


def challenge_for(verifier: str, method: str = "S256") -> str:
    if method == "plain":
        return verifier
    if method != "S256":
        raise ValueError(f"Unsupported PKCE method: {method}")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return b64url(digest)


def generate_state() -> str:
    return b64url(secrets.token_bytes(24))


def generate_nonce() -> str:
    return b64url(secrets.token_bytes(24))


@dataclass(frozen=True)
class PkcePair:
    verifier: str
    challenge: str
    method: str = "S256"


def new_pkce_pair(method: str = "S256") -> PkcePair:
    verifier = generate_verifier()
    return PkcePair(verifier=verifier, challenge=challenge_for(verifier, method), method=method)


def verify_state(expected: str | None, received: str | None) -> bool:
    if not expected or not received:
        return False
    return secrets.compare_digest(expected, received)
