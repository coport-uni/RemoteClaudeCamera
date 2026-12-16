"""Tests for token validation and the Authorization header check."""

from __future__ import annotations

import pytest

from wincam.security import (
    InvalidTokenError,
    is_authorized,
    min_token_length,
    validate_auth_token,
)

valid_token = "ab" * (min_token_length // 2)
other_token = "cd" * (min_token_length // 2)


def test_valid_token_is_accepted_without_whitespace() -> None:
    assert validate_auth_token(f"  {valid_token}\n") == valid_token


def test_longer_tokens_are_accepted() -> None:
    longer = valid_token + "ef"
    assert validate_auth_token(longer) == longer


@pytest.mark.parametrize(
    "token",
    [
        "",
        "   ",
        valid_token[:-1],
        "zz" * (min_token_length // 2),
    ],
    ids=["empty", "blank", "too-short", "not-hex"],
)
def test_weak_tokens_are_rejected(token: str) -> None:
    with pytest.raises(InvalidTokenError):
        validate_auth_token(token)


def test_bearer_header_with_the_token_is_authorized() -> None:
    assert is_authorized(f"Bearer {valid_token}", valid_token)


def test_scheme_is_case_insensitive() -> None:
    assert is_authorized(f"bearer {valid_token}", valid_token)


@pytest.mark.parametrize(
    "header",
    [None, "", valid_token, f"Basic {valid_token}", f"Bearer {other_token}"],
    ids=["absent", "empty", "no-scheme", "basic", "wrong-token"],
)
def test_other_headers_are_refused(header: str | None) -> None:
    assert not is_authorized(header, valid_token)
