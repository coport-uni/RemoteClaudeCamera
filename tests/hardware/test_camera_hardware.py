"""Real-webcam checks; run with ``uv run pytest -m hardware``."""

from __future__ import annotations

import pytest

from wincam.camera import Camera
from wincam.config import Settings

pytestmark = pytest.mark.hardware

min_useful_width = 640
black_frame_level = 10.0


def test_real_camera_delivers_a_lit_frame() -> None:
    camera = Camera.from_settings(Settings())
    try:
        frame = camera.get_frame()
    finally:
        camera.close()
    width, _ = frame.size
    assert width >= min_useful_width
    assert float(frame.image.mean()) > black_frame_level


def test_real_camera_gives_newer_frames() -> None:
    camera = Camera.from_settings(Settings())
    try:
        first = camera.get_frame()
        second = camera.get_frame()
    finally:
        camera.close()
    assert second.sequence > first.sequence
    assert second.captured_at > first.captured_at
