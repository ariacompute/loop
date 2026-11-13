"""PKCE extras: unsupported method and nonce generation."""

from __future__ import annotations

import pytest

from loop.oauth.pkce import b64url, challenge_for, generate_nonce, generate_verifier


def test_b64url_no_padding() -> None:
    assert "=" not in b64url(b"hello world!!")


def test_challenge_unsupported_method() -> None:
    with pytest.raises(ValueError):
        challenge_for("verifier", "MD5")


def test_generate_nonce() -> None:
    n1 = generate_nonce()
    n2 = generate_nonce()
    assert n1 != n2
    assert generate_verifier(43)  # min length accepted
