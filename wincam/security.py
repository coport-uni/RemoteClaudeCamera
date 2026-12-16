"""Bearer token checks for the HTTP API.

The fail-closed start and the constant-time comparison follow the
reference project bkosciow/mcp_camera (MIT, commit e1ffd98); the code
here is written for wincam.
"""

from __future__ import annotations

import hmac
import re

min_token_length = 64
token_pattern = re.compile(rf"^[0-9a-fA-F]{{{min_token_length},}}$")
bearer_scheme = "bearer"


class InvalidTokenError(ValueError):
    """``CAM_AUTH_TOKEN`` is missing or too weak to start the server."""


def validate_auth_token(token: str) -> str:
    """Check the server token before the server starts.

    Args:
        token: Value of ``CAM_AUTH_TOKEN``.

    Returns:
        The token without surrounding whitespace.

    Raises:
        InvalidTokenError: If the token is empty, or is not at least
            64 hexadecimal characters (spec §5).
    """
    stripped = token.strip()
    if not stripped:
        raise InvalidTokenError(
            "CAM_AUTH_TOKEN is not set; refusing to start without"
            " authentication. Run `python -m wincam.make_token` to add"
            " one to .env."
        )
    if not token_pattern.fullmatch(stripped):
        raise InvalidTokenError(
            f"CAM_AUTH_TOKEN must be at least {min_token_length}"
            " hexadecimal characters."
        )
    return stripped


def is_authorized(authorization: str | None, expected_token: str) -> bool:
    """Check an ``Authorization`` header against the server token.

    The comparison takes the same time whether or not the tokens share
    a prefix, so response timing does not leak the token.

    Args:
        authorization: The raw header value, or ``None`` if absent.
        expected_token: The validated server token.

    Returns:
        Whether the header is ``Bearer <expected_token>``.
    """
    if authorization is None:
        return False
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() != bearer_scheme:
        return False
    return hmac.compare_digest(
        credentials.strip().encode("utf-8"), expected_token.encode("utf-8")
    )
