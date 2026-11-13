"""PKCE and state correctness."""

from __future__ import annotations

import pytest

from loop.oauth.pkce import (
    challenge_for,
    generate_state,
    generate_verifier,
    new_pkce_pair,
    verify_state,
)


def test_verifier_length_and_charset() -> None:
    verifier = generate_verifier()
    assert 43 <= len(verifier) <= 128
    assert all(ch.isalnum() or ch in "-_" for ch in verifier)


def test_verifier_rejects_bad_length() -> None:
    with pytest.raises(ValueError):
        generate_verifier(10)


def test_s256_challenge_matches_rfc_example() -> None:
    # RFC 7636 Appendix B
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    expected = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert challenge_for(verifier, "S256") == expected


def test_plain_challenge_equals_verifier() -> None:
    verifier = generate_verifier()
    assert challenge_for(verifier, "plain") == verifier


def test_new_pair_is_consistent() -> None:
    pair = new_pkce_pair()
    assert pair.method == "S256"
    assert challenge_for(pair.verifier, pair.method) == pair.challenge


def test_state_compare() -> None:
    state = generate_state()
    assert verify_state(state, state) is True
    assert verify_state(state, "other") is False
    assert verify_state(None, state) is False


def test_state_uniqueness() -> None:
    states = {generate_state() for _ in range(50)}
    assert len(states) == 50
