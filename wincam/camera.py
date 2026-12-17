"""Webcam access through one dedicated capture thread.

Only the thread started here opens the webcam. It reads frames
continuously and keeps the newest one, so a photo never comes from a
stale driver buffer (the reference project discards three frames per
request instead). When nobody asks for a frame for
``idle_close_seconds``, the thread releases the camera, which turns the
camera indicator off; the next request opens it again.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import cv2
import numpy as np

from wincam.config import Backend, Settings
from wincam.imaging import Frame

logger = logging.getLogger(__name__)

backend_ids: dict[Backend, int] = {
    "dshow": cv2.CAP_DSHOW,
    "msmf": cv2.CAP_MSMF,
    "any": cv2.CAP_ANY,
}

default_frame_timeout_seconds = 5.0
# Opening the webcam took 1.9 to 2.8 s in 439 of 441 opens of the
# stage 8 run, but 5.3 s and 11.9 s twice. The frame timeout starts only
# once the camera is open, so a slow open has its own, wider limit; with
# the frame timeout it stays under the 30 s read timeout of tools/cam.py.
default_open_timeout_seconds = 20.0
default_probe_timeout_seconds = 30.0
default_max_read_failures = 10
thread_join_seconds = 5.0

# Standard sizes tried by the resolution probe, the same list as the
# reference project bkosciow/mcp_camera (MIT, commit e1ffd98).
standard_sizes: tuple[tuple[int, int], ...] = (
    (640, 480),
    (800, 600),
    (1024, 768),
    (1280, 720),
    (1280, 960),
    (1600, 1200),
    (1920, 1080),
    (2560, 1440),
    (3840, 2160),
)


class CaptureDevice(Protocol):
    """The part of ``cv2.VideoCapture`` that the camera thread uses."""

    def isOpened(self) -> bool:  # noqa: N802 -- OpenCV method name.
        """Return whether the device was opened."""
        ...

    def read(self) -> tuple[bool, Any]:
        """Grab and decode the next frame."""
        ...

    def get(self, property_id: int) -> float:
        """Read a capture property."""
        ...

    def set(self, property_id: int, value: float) -> bool:
        """Change a capture property."""
        ...

    def release(self) -> None:
        """Close the device."""
        ...


CaptureFactory = Callable[[], CaptureDevice]
Clock = Callable[[], float]


class CameraUnavailableError(Exception):
    """The webcam cannot be opened or stopped delivering frames.

    The usual causes are a wrong ``CAM_INDEX`` or an unplugged USB
    camera, the Windows camera privacy setting, or another application
    holding the camera. On the stage 0 laptop DirectShow shares the
    webcam between applications, so the last cause may never occur
    there (``docs/verification/stage-2.md``).
    """


@dataclass(frozen=True)
class CapturedFrame:
    """One frame and when it was read.

    Attributes:
        image: Frame in BGR order.
        captured_at: Wall-clock time of the read, seconds since the
            Unix epoch.
        sequence: Number of the frame since the camera thread started.
    """

    image: Frame
    captured_at: float
    sequence: int

    @property
    def size(self) -> tuple[int, int]:
        """Width and height of the frame in pixels."""
        height, width = self.image.shape[:2]
        return width, height


def open_opencv_capture(settings: Settings) -> CaptureDevice:
    """Open the webcam named by the settings with OpenCV.

    The requested size is a hint: a camera without that mode returns
    its nearest mode (1280x720 on the stage 0 laptop).
    """
    capture = cv2.VideoCapture(settings.index, backend_ids[settings.backend])
    if capture.isOpened():
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, settings.width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.height)
    return capture


class Camera:
    """Shared webcam that opens on demand and closes when idle.

    Args:
        capture_factory: Opens the capture device; called on every
            (re)open.
        warmup_frames: Frames discarded right after opening so that
            exposure can settle.
        idle_close_seconds: Close the camera after this many seconds
            without a request; 0 keeps it open.
        frame_timeout_seconds: Longest wait for a fresh frame once the
            camera is open.
        open_timeout_seconds: Longest wait for the camera to open,
            warm-up frames included.
        max_read_failures: Consecutive failed reads before the camera
            is reopened once; a second run of failures is an error.
        probe_sizes: Sizes tried by ``supported_sizes``.
        clock: Monotonic clock for the idle timer, replaceable in
            tests.
        wall_clock: Clock for ``CapturedFrame.captured_at``.
    """

    def __init__(
        self,
        capture_factory: CaptureFactory,
        warmup_frames: int = 5,
        idle_close_seconds: float = 30.0,
        frame_timeout_seconds: float = default_frame_timeout_seconds,
        open_timeout_seconds: float = default_open_timeout_seconds,
        max_read_failures: int = default_max_read_failures,
        probe_sizes: tuple[tuple[int, int], ...] = standard_sizes,
        clock: Clock = time.monotonic,
        wall_clock: Clock = time.time,
    ) -> None:
        self._capture_factory = capture_factory
        self._warmup_frames = warmup_frames
        self._idle_close_seconds = idle_close_seconds
        self._frame_timeout_seconds = frame_timeout_seconds
        self._open_timeout_seconds = open_timeout_seconds
        self._max_read_failures = max_read_failures
        self._probe_sizes = probe_sizes
        self._clock = clock
        self._wall_clock = wall_clock

        self._condition = threading.Condition()
        self._thread: threading.Thread | None = None
        self._running = False
        self._stop_requested = False
        self._device_open = False
        self._opened_at = 0.0
        self._latest: CapturedFrame | None = None
        self._sequence = 0
        self._error: str | None = None
        self._last_request = clock()
        self._supported_sizes: list[tuple[int, int]] | None = None
        self._probe_requested = False

    @classmethod
    def from_settings(cls, settings: Settings) -> Camera:
        """Build the camera for the real webcam described by settings."""
        return cls(
            capture_factory=lambda: open_opencv_capture(settings),
            warmup_frames=settings.warmup_frames,
            idle_close_seconds=settings.idle_close_seconds,
            open_timeout_seconds=settings.open_timeout_seconds,
        )

    @property
    def is_open(self) -> bool:
        """Whether the capture device is open right now."""
        with self._condition:
            return self._device_open

    @property
    def last_frame_size(self) -> tuple[int, int] | None:
        """Width and height of the newest frame, if any was read."""
        with self._condition:
            return None if self._latest is None else self._latest.size

    def supported_sizes(
        self, timeout: float = default_probe_timeout_seconds
    ) -> list[tuple[int, int]]:
        """Return the standard sizes the camera accepts.

        The first call tries every size of ``probe_sizes`` on the device,
        which took about 6 s on the stage 0 laptop, and opens the camera
        if needed; later calls return the stored result.

        Args:
            timeout: Longest wait for the probe in seconds.

        Returns:
            Accepted sizes as (width, height), smallest first.

        Raises:
            CameraUnavailableError: If the camera cannot be opened or the
                probe does not finish in time.
        """
        deadline = time.monotonic() + timeout
        with self._condition:
            if self._supported_sizes is not None:
                return list(self._supported_sizes)
            self._last_request = self._clock()
            self._probe_requested = True
            self._start_thread_locked()
            while self._supported_sizes is None:
                self._check_thread_locked()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CameraUnavailableError(
                        f"resolution probe did not finish within {timeout} s"
                    )
                self._condition.wait(remaining)
            return list(self._supported_sizes)

    def get_frame(self, timeout: float | None = None) -> CapturedFrame:
        """Return a frame read after this call started.

        Opens the camera first if it is closed, which takes the open
        time plus the warm-up frames. That time counts against
        ``open_timeout_seconds``, not against ``timeout``.

        Args:
            timeout: Longest wait in seconds once the camera is open;
                defaults to the constructor's ``frame_timeout_seconds``.

        Returns:
            The fresh frame.

        Raises:
            CameraUnavailableError: If the camera cannot be opened, stops
                delivering frames, or no frame arrives in time.
        """
        wait_seconds = (
            self._frame_timeout_seconds if timeout is None else timeout
        )
        started = time.monotonic()
        with self._condition:
            self._last_request = self._clock()
            self._start_thread_locked()
            wanted = self._sequence + 1
            while self._latest is None or self._latest.sequence < wanted:
                self._check_thread_locked()
                if self._device_open:
                    deadline = max(started, self._opened_at) + wait_seconds
                    message = (
                        f"no frame from the camera within {wait_seconds} s"
                    )
                else:
                    deadline = started + self._open_timeout_seconds
                    message = (
                        "the camera did not open within"
                        f" {self._open_timeout_seconds} s"
                    )
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CameraUnavailableError(message)
                self._condition.wait(remaining)
            return self._latest

    def close(self) -> None:
        """Stop the capture thread and release the camera."""
        with self._condition:
            self._stop_requested = True
            thread = self._thread
            self._condition.notify_all()
        if thread is not None:
            thread.join(thread_join_seconds)

    def _check_thread_locked(self) -> None:
        """Raise the thread's error, or restart a thread that ended.

        A thread that closed for idleness just as a request arrived ends
        without an error; starting a new one keeps that request from
        waiting until its timeout.
        """
        if self._running:
            return
        if self._error is not None:
            raise CameraUnavailableError(self._error)
        self._last_request = self._clock()
        self._start_thread_locked()

    def _start_thread_locked(self) -> None:
        if self._running:
            return
        self._running = True
        self._stop_requested = False
        self._error = None
        self._thread = threading.Thread(
            target=self._run, name="wincam-capture", daemon=True
        )
        self._thread.start()

    def _run(self) -> None:
        device = self._open_device()
        reconnected = False
        failures = 0
        try:
            while device is not None and not self._should_stop():
                if self._probe_pending():
                    self._probe_sizes_on(device)
                ok, image = device.read()
                if ok and image is not None:
                    failures = 0
                    reconnected = False
                    self._publish(image)
                    continue
                failures += 1
                if failures < self._max_read_failures:
                    continue
                device.release()
                device = None
                if reconnected:
                    self._fail("the camera stopped delivering frames")
                    break
                logger.warning(
                    "camera read failed %d times; reopening", failures
                )
                reconnected = True
                failures = 0
                device = self._open_device()
        finally:
            if device is not None:
                device.release()
            with self._condition:
                self._device_open = False
                self._running = False
                self._condition.notify_all()
            logger.info("camera closed")

    def _open_device(self) -> CaptureDevice | None:
        with self._condition:
            self._device_open = False
        started = time.perf_counter()
        try:
            device = self._capture_factory()
        except Exception as error:  # noqa: BLE001 -- driver errors vary.
            self._fail(f"cannot open the camera: {error}")
            return None
        if not device.isOpened():
            device.release()
            self._fail(
                "cannot open the camera: it is missing, blocked by the"
                " Windows camera privacy setting, or held by another app"
            )
            return None
        for _ in range(self._warmup_frames):
            device.read()
        with self._condition:
            self._device_open = True
            self._opened_at = time.monotonic()
            self._condition.notify_all()
        logger.info("camera opened in %.3f s", time.perf_counter() - started)
        return device

    def _probe_pending(self) -> bool:
        with self._condition:
            return self._probe_requested

    def _probe_sizes_on(self, device: CaptureDevice) -> None:
        """Try each probe size on the device, then restore the mode."""
        started = time.perf_counter()
        original_width = device.get(cv2.CAP_PROP_FRAME_WIDTH)
        original_height = device.get(cv2.CAP_PROP_FRAME_HEIGHT)
        accepted: list[tuple[int, int]] = []
        for width, height in self._probe_sizes:
            device.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            device.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            actual = (
                round(device.get(cv2.CAP_PROP_FRAME_WIDTH)),
                round(device.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            )
            if actual == (width, height):
                accepted.append(actual)
        device.set(cv2.CAP_PROP_FRAME_WIDTH, original_width)
        device.set(cv2.CAP_PROP_FRAME_HEIGHT, original_height)
        logger.info(
            "resolution probe took %.3f s: %s",
            time.perf_counter() - started,
            accepted,
        )
        with self._condition:
            self._supported_sizes = accepted
            self._probe_requested = False
            self._condition.notify_all()

    def _should_stop(self) -> bool:
        with self._condition:
            if self._stop_requested:
                return True
            if self._idle_close_seconds <= 0:
                return False
            idle = self._clock() - self._last_request
            return idle >= self._idle_close_seconds

    def _publish(self, image: Any) -> None:
        frame = np.asarray(image, dtype=np.uint8)
        with self._condition:
            self._sequence += 1
            self._latest = CapturedFrame(
                frame, self._wall_clock(), self._sequence
            )
            self._condition.notify_all()

    def _fail(self, message: str) -> None:
        logger.error(message)
        with self._condition:
            self._error = message
            self._condition.notify_all()
