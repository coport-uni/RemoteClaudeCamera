"""Stand-ins for the webcam and the clock, shared by the test suites.

``FakeCapture`` behaves like ``cv2.VideoCapture`` for the calls the
camera thread makes. Every frame carries its frame number in its first
pixels, so a test can tell which read produced a frame.
"""

from __future__ import annotations

import time
from typing import Any

import cv2
import numpy as np

from wincam.imaging import Frame

frame_width = 16
frame_height = 12
default_read_delay_seconds = 0.002
byte_range = 256


def make_numbered_frame(
    number: int,
    size: tuple[int, int] = (frame_width, frame_height),
    background: Frame | None = None,
) -> Frame:
    """Build a frame whose first three bytes encode ``number``.

    The rest of the frame is black, or a copy of ``background`` when one
    of the right size is given.
    """
    width, height = size
    if background is not None and background.shape[:2] == (height, width):
        frame = background.copy()
    else:
        frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[0, 0] = [
        number % byte_range,
        number // byte_range % byte_range,
        number // byte_range**2 % byte_range,
    ]
    return frame


def read_frame_number(frame: Frame) -> int:
    """Recover the number written by ``make_numbered_frame``."""
    low, middle, high = (int(value) for value in frame[0, 0])
    return low + middle * byte_range + high * byte_range**2


class FakeCapture:
    """A capture device that returns numbered frames.

    Args:
        opened: Whether opening succeeds.
        good_reads: Number of successful reads before every read fails;
            ``None`` never fails.
        read_delay_seconds: Real time each read takes, standing in for
            the camera's frame interval.
        size: Width and height of the frames.
        modes: Sizes the device accepts through ``set``; the frame
            size is always one of them.
        release_delay_seconds: Real time ``release`` takes, to hold the
            camera thread inside its shutdown.
        background: Image the frames show behind their number.
    """

    def __init__(
        self,
        opened: bool = True,
        good_reads: int | None = None,
        read_delay_seconds: float = default_read_delay_seconds,
        size: tuple[int, int] = (frame_width, frame_height),
        modes: tuple[tuple[int, int], ...] | None = None,
        release_delay_seconds: float = 0.0,
        background: Frame | None = None,
    ) -> None:
        self.opened = opened
        self.good_reads = good_reads
        self.read_delay_seconds = read_delay_seconds
        self.size = size
        self.modes = (size,) if modes is None else modes
        self.requested = list(size)
        self.read_count = 0
        self.set_count = 0
        self.released = False
        self.release_delay_seconds = release_delay_seconds
        self.background = background

    def isOpened(self) -> bool:  # noqa: N802 -- OpenCV method name.
        """Return whether opening succeeded."""
        return self.opened and not self.released

    def read(self) -> tuple[bool, Any]:
        """Return the next numbered frame, or a failure."""
        time.sleep(self.read_delay_seconds)
        self.read_count += 1
        if self.good_reads is not None and self.read_count > self.good_reads:
            return False, None
        return True, make_numbered_frame(
            self.read_count, self.size, self.background
        )

    def get(self, property_id: int) -> float:
        """Return the frame size, or 0 for other properties."""
        if property_id == cv2.CAP_PROP_FRAME_WIDTH:
            return float(self.size[0])
        if property_id == cv2.CAP_PROP_FRAME_HEIGHT:
            return float(self.size[1])
        return 0.0

    def set(self, property_id: int, value: float) -> bool:
        """Switch to the requested size if it is one of the modes."""
        self.set_count += 1
        if property_id == cv2.CAP_PROP_FRAME_WIDTH:
            self.requested[0] = round(value)
        elif property_id == cv2.CAP_PROP_FRAME_HEIGHT:
            self.requested[1] = round(value)
        else:
            return False
        wanted = (self.requested[0], self.requested[1])
        if wanted in self.modes:
            self.size = wanted
        return True

    def release(self) -> None:
        """Mark the device as closed."""
        time.sleep(self.release_delay_seconds)
        self.released = True


class FakeCaptureFactory:
    """Hands out prepared captures in order, then fresh working ones.

    Args:
        captures: Captures to hand out first.
        open_delay_seconds: Real time each open takes, standing in for
            a slow driver.
    """

    def __init__(
        self, *captures: FakeCapture, open_delay_seconds: float = 0.0
    ) -> None:
        self.prepared = list(captures)
        self.opened: list[FakeCapture] = []
        self.open_delay_seconds = open_delay_seconds

    def __call__(self) -> FakeCapture:
        """Open the next capture."""
        time.sleep(self.open_delay_seconds)
        capture = self.prepared.pop(0) if self.prepared else FakeCapture()
        self.opened.append(capture)
        return capture


class FakeClock:
    """A monotonic clock that moves only when a test advances it."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        """Return the current fake time."""
        return self.now

    def advance(self, seconds: float) -> None:
        """Move the clock forward."""
        self.now += seconds


def wait_until(condition: Any, timeout_seconds: float = 2.0) -> bool:
    """Poll ``condition()`` in real time until it is true or time runs out."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(default_read_delay_seconds)
    return bool(condition())
