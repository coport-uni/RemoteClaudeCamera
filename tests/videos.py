"""Synthetic mp4 files whose content is known frame by frame."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from wincam.imaging import Frame

# mp4v needs even sizes; small frames keep the files tiny.
video_width = 64
video_height = 48
video_fps = 10.0
background_level = 20
square_level = 235
square_size = 24
# The event video: a bright square appears and later disappears.
event_frame_count = 60
square_appears = 30
square_disappears = 45


def write_video(
    path: Path, frames: list[Frame], fps: float = video_fps
) -> None:
    """Write frames to an mp4 the way the recorder does (mp4v)."""
    fourcc = cv2.VideoWriter.fourcc(*"mp4v")
    writer = cv2.VideoWriter(
        str(path), fourcc, fps, (video_width, video_height)
    )
    assert writer.isOpened()
    for frame in frames:
        writer.write(frame)
    writer.release()


def plain_frame(level: int) -> Frame:
    """A frame of one grey level."""
    return np.full((video_height, video_width, 3), level, dtype=np.uint8)


def ramp_frames(count: int, step: int) -> list[Frame]:
    """Frames whose grey level is ``index * step``, so a frame's level
    tells its index."""
    return [plain_frame(index * step) for index in range(count)]


def event_frames() -> list[Frame]:
    """Still background, a square from ``square_appears`` to just before
    ``square_disappears``, then still background again."""
    frames = []
    for index in range(event_frame_count):
        frame = plain_frame(background_level)
        if square_appears <= index < square_disappears:
            frame[:square_size, :square_size] = square_level
        frames.append(frame)
    return frames
