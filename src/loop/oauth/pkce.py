"""PKCE (RFC 7636) 与 state/nonce 工具。"""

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
            f"code_verifier 长度必须在 {MIN_VERIFIER_LEN}-{MAX_VERIFIER_LEN} 之间"
        )
    # token_bytes 保证熵足够；截断到目标长度
    return b64url(secrets.token_bytes(length))[:length]


def challenge_for(verifier: str, method: str = "S256") -> str:
    if method == "plain":
        return verifier
    if method != "S256":
        raise ValueError(f"不支持的 PKCE 方法：{method}")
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
