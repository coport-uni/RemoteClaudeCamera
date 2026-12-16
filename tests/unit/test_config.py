"""Tests for the CAM_ settings."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from wincam.config import Settings

spec_port = 8579
spec_idle_close_seconds = 30.0
spec_storage_limit_mb = 2000
override_port = 9000


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep CAM_ variables of the developer's shell out of the tests."""
    for name in list(Settings.model_fields):
        monkeypatch.delenv(f"CAM_{name.upper()}", raising=False)


def test_defaults_follow_the_spec() -> None:
    settings = Settings(_env_file=None)
    assert settings.host == "127.0.0.1"
    assert settings.port == spec_port
    assert settings.auth_token == ""
    assert settings.backend == "dshow"
    assert settings.idle_close_seconds == spec_idle_close_seconds
    assert settings.storage_limit_mb == spec_storage_limit_mb


def test_environment_overrides_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CAM_PORT", str(override_port))
    monkeypatch.setenv("CAM_BACKEND", "msmf")
    settings = Settings(_env_file=None)
    assert settings.port == override_port
    assert settings.backend == "msmf"


def test_env_file_is_read(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"CAM_PORT={override_port}\n", encoding="utf-8")
    assert Settings(_env_file=env_file).port == override_port


def test_unknown_backend_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAM_BACKEND", "v4l2")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_negative_idle_time_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CAM_IDLE_CLOSE_SECONDS", "-1")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
