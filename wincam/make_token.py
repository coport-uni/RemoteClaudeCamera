"""Create the server token: ``python -m wincam.make_token``.

Appends ``CAM_AUTH_TOKEN=<64 hex characters>`` to ``.env`` without
printing the token, so it never appears in a terminal log. Copy it from
``.env`` into the client's ``.claude/settings.local.json`` by hand.
"""

from __future__ import annotations

import argparse
import secrets
import sys
from pathlib import Path

from wincam.security import min_token_length

token_bytes = min_token_length // 2
variable_name = "CAM_AUTH_TOKEN"


def has_token(env_file: Path) -> bool:
    """Return whether the file already sets ``CAM_AUTH_TOKEN``."""
    if not env_file.exists():
        return False
    lines = env_file.read_text(encoding="utf-8").splitlines()
    return any(line.startswith(f"{variable_name}=") for line in lines)


def append_token(env_file: Path) -> None:
    """Append a new random token to the file."""
    token = secrets.token_hex(token_bytes)
    prefix = ""
    if env_file.exists():
        text = env_file.read_text(encoding="utf-8")
        prefix = "" if text == "" or text.endswith("\n") else "\n"
    with env_file.open("a", encoding="utf-8") as handle:
        handle.write(f"{prefix}{variable_name}={token}\n")


def main(argv: list[str]) -> int:
    """Write a token to ``.env`` unless one is already there."""
    parser = argparse.ArgumentParser(prog="python -m wincam.make_token")
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    arguments = parser.parse_args(argv)
    env_file: Path = arguments.env_file
    if has_token(env_file):
        print(f"{env_file} already sets {variable_name}; nothing changed.")
        return 0
    append_token(env_file)
    print(f"Added {variable_name} to {env_file}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
