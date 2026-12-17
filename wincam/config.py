"""Server settings read from ``CAM_`` environment variables and ``.env``.

Defaults follow spec §5. ``backend`` and the recording format were fixed
by the stage 1 measurements in ``docs/verification/stage-1.md``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Backend = Literal["dshow", "msmf", "any"]


class Settings(BaseSettings):
    """All tunable values of the wincam server.

    ``auth_token`` may be empty here so that tools such as
    ``wincam.snap`` can run without one; the HTTP server refuses to
    start without a valid token.
    """

    model_config = SettingsConfigDict(
        env_prefix="CAM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8579, ge=1, le=65535)
    auth_token: str = ""
    name: str = "laptop"

    index: int = Field(default=0, ge=0)
    backend: Backend = "dshow"
    width: int = Field(default=1920, ge=160)
    height: int = Field(default=1080, ge=120)
    jpeg_quality: int = Field(default=85, ge=1, le=100)
    warmup_frames: int = Field(default=5, ge=0)
    idle_close_seconds: float = Field(default=30.0, ge=0.0)
    open_timeout_seconds: float = Field(default=20.0, gt=0.0)

    record_dir: Path = Path("recordings")
    record_max_seconds: int = Field(default=600, ge=1)
    storage_limit_mb: int = Field(default=2000, ge=1)

    log_level: str = "INFO"
    log_dir: Path = Path("logs")
    log_max_mb: int = Field(default=10, ge=1)
    # At logon the Wi-Fi may not have its address yet; wait this long
    # for CAM_HOST before giving up.
    bind_wait_seconds: float = Field(default=300.0, ge=0.0)
