"""Stand-ins for the webcam and the clock, shared by the test suites.

``FakeCapture`` behaves like ``cv2.VideoCapture`` for the calls the
camera thread makes. Every frame carries its frame number in its first
pixels, so a test can tell which read produced a frame.
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from wincam.imaging import Frame

frame_width = 16
frame_height = 12
default_read_delay_seconds = 0.002
byte_range = 256


def make_numbered_frame(number: int) -> Frame:
    """Build a small frame whose first three bytes encode ``number``."""
    frame = np.zeros((frame_height, frame_width, 3), dtype=np.uint8)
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
    """

    def __init__(
        self,
        opened: bool = True,
        good_reads: int | None = None,
        read_delay_seconds: float = default_read_delay_seconds,
    ) -> None:
        self.opened = opened
        self.good_reads = good_reads
        self.read_delay_seconds = read_delay_seconds
        self.read_count = 0
        self.released = False

    def isOpened(self) -> bool:  # noqa: N802 -- OpenCV method name.
        """Return whether opening succeeded."""
        return self.opened and not self.released

    def read(self) -> tuple[bool, Any]:
        """Return the next numbered frame, or a failure."""
        time.sleep(self.read_delay_seconds)
        self.read_count += 1
        if self.good_reads is not None and self.read_count > self.good_reads:
            return False, None
        return True, make_numbered_frame(self.read_count)

    def get(self, property_id: int) -> float:
        """Return 0 for every property, as OpenCV does when unknown."""
        return 0.0

    def release(self) -> None:
        """Mark the device as closed."""
        self.released = True


class FakeCaptureFactory:
    """Hands out prepared captures in order, then fresh working ones."""

    def __init__(self, *captures: FakeCapture) -> None:
        self.prepared = list(captures)
        self.opened: list[FakeCapture] = []

    def __call__(self) -> FakeCapture:
        """Open the next capture."""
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
