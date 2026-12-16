"""Server-side video recording from the shared camera.

The number of frames in the file follows elapsed time, not the number of
frames the camera delivered: after ``t`` seconds the file holds about
``t * fps`` frames, repeating the newest frame when the camera is slower
than ``fps`` and skipping frames when it is faster. Stage 1 showed why:
writing every frame of a 30 fps camera into a 15 fps file made 3 s of
capture play for 5.9 s.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

import cv2

from wincam.camera import Camera, CameraUnavailableError, Clock
from wincam.imaging import Frame, render
from wincam.storage import RecordingStore

logger = logging.getLogger(__name__)

recording_codec = "mp4v"
min_fps = 1
max_fps = 30
min_width = 160
max_width_limit = 1920
min_seconds = 1
join_seconds = 10.0
# The loop sleeps until started + n / fps, and floating-point rounding
# can leave elapsed * fps a hair below n; without this margin frame n
# would never fall due and the loop would spin on zero-length sleeps.
timing_tolerance_seconds = 1e-6


class VideoWriter(Protocol):
    """The part of ``cv2.VideoWriter`` the recorder uses."""

    def isOpened(self) -> bool:  # noqa: N802 -- OpenCV method name.
        """Return whether the file could be created."""
        ...

    def write(self, image: Frame) -> None:
        """Append one frame."""
        ...

    def release(self) -> None:
        """Close the file."""
        ...


WriterFactory = Callable[[Path, float, tuple[int, int]], VideoWriter]
Sleep = Callable[[float], None]


def open_opencv_writer(
    path: Path, fps: float, size: tuple[int, int]
) -> VideoWriter:
    """Create an mp4v file with OpenCV (codec chosen in stage 1)."""
    fourcc = cv2.VideoWriter.fourcc(*recording_codec)
    return cv2.VideoWriter(str(path), fourcc, fps, size)


def frames_due(elapsed: float, fps: int) -> int:
    """Frames the file should hold ``elapsed`` seconds after the start.

    The first frame is due at once; frame ``n`` (counting from 0) is due
    at ``n / fps`` seconds.
    """
    return math.floor((max(0.0, elapsed) + timing_tolerance_seconds) * fps) + 1


def final_frame_count(duration: float, fps: int) -> int:
    """Frames a file of ``duration`` seconds holds when it is closed."""
    return max(1, round(duration * fps))


class AlreadyRecordingError(Exception):
    """A recording is running already."""


class NotRecordingError(Exception):
    """No recording is running."""


class StorageFullError(Exception):
    """The recording folder reached ``CAM_STORAGE_LIMIT_MB``."""


@dataclass(frozen=True)
class RecordingStarted:
    """Answer to a start request."""

    name: str
    started_at: float
    max_seconds: int
    fps: int


@dataclass(frozen=True)
class RecordingResult:
    """A finished recording."""

    name: str
    seconds: float
    frames: int
    bytes: int
    error: str | None = None


@dataclass(frozen=True)
class RecordingStatus:
    """Snapshot of the recorder."""

    recording: bool
    name: str | None
    elapsed_seconds: float
    frames: int
    max_seconds: int | None


@dataclass
class _Session:
    name: str
    max_seconds: int
    fps: int
    max_width: int
    started: float
    started_at: float
    stop_event: threading.Event
    thread: threading.Thread | None = None
    frames: int = 0
    result: RecordingResult | None = None


class Recorder:
    """Records the shared camera into the recording folder.

    Args:
        camera: The camera shared with photo requests.
        store: The recording folder.
        storage_limit_mb: Refuse to start at or above this many MB.
        writer_factory: Creates the video file; replaceable in tests.
        clock: Monotonic clock for elapsed time.
        sleep: Waits between frames; tests pass one that advances a
            fake clock.
        wall_clock: Clock for start times and file names.
    """

    def __init__(
        self,
        camera: Camera,
        store: RecordingStore,
        storage_limit_mb: int,
        writer_factory: WriterFactory = open_opencv_writer,
        clock: Clock = time.monotonic,
        sleep: Sleep = time.sleep,
        wall_clock: Clock = time.time,
    ) -> None:
        self._camera = camera
        self._store = store
        self._storage_limit_mb = storage_limit_mb
        self._writer_factory = writer_factory
        self._clock = clock
        self._sleep = sleep
        self._wall_clock = wall_clock
        self._lock = threading.Lock()
        self._session: _Session | None = None

    @property
    def store(self) -> RecordingStore:
        """The recording folder this recorder writes to."""
        return self._store

    def start(
        self, max_seconds: int, fps: int, max_width: int
    ) -> RecordingStarted:
        """Start recording in the background.

        Args:
            max_seconds: Stop by itself after this long.
            fps: Frames per second in the file.
            max_width: Largest frame width in the file.

        Returns once the camera delivers frames, so the file starts with
        a live picture.

        Raises:
            AlreadyRecordingError: If a recording is running.
            StorageFullError: If the folder is at its size limit.
            CameraUnavailableError: If the camera cannot be opened.
        """
        with self._lock:
            if self._running_locked():
                raise AlreadyRecordingError("a recording is running")
            if self._store.is_full(self._storage_limit_mb):
                raise StorageFullError(
                    f"recording folder reached {self._storage_limit_mb} MB"
                )
            # Open the camera before the clock starts. Otherwise the open
            # time (about 2 s here) fills the start of the file with
            # copies of the first frame, as the stage 4 check showed.
            self._camera.get_frame()
            started_at = self._wall_clock()
            name = self._store.new_name(datetime.fromtimestamp(started_at))
            session = _Session(
                name=name,
                max_seconds=max_seconds,
                fps=fps,
                max_width=max_width,
                started=self._clock(),
                started_at=started_at,
                stop_event=threading.Event(),
            )
            session.thread = threading.Thread(
                target=self._record,
                args=(session,),
                name="wincam-record",
                # A file cut off at process exit stays a .part.mp4 and
                # is moved to incomplete/ on the next start.
                daemon=True,
            )
            self._session = session
            session.thread.start()
        logger.info("recording %s started", name)
        return RecordingStarted(name, started_at, max_seconds, fps)

    def stop(self) -> RecordingResult:
        """Stop the running recording and close its file.

        Raises:
            NotRecordingError: If no recording is running, including one
                that already stopped at ``max_seconds``.
        """
        with self._lock:
            session = self._session
            if session is None or not self._running_locked():
                raise NotRecordingError("no recording is running")
        session.stop_event.set()
        if session.thread is not None:
            session.thread.join(join_seconds)
        if session.result is None:
            raise NotRecordingError("the recording did not finish")
        return session.result

    def status(self) -> RecordingStatus:
        """Report whether a recording runs and how far it is."""
        with self._lock:
            session = self._session
            if session is None or not self._running_locked():
                return RecordingStatus(False, None, 0.0, 0, None)
            elapsed = self._clock() - session.started
            return RecordingStatus(
                True, session.name, elapsed, session.frames, session.max_seconds
            )

    def is_recording(self, name: str | None = None) -> bool:
        """Whether a recording runs, optionally the one named ``name``."""
        with self._lock:
            if not self._running_locked():
                return False
            assert self._session is not None
            return name is None or self._session.name == name

    def close(self) -> None:
        """Stop and close a running recording, for server shutdown."""
        try:
            self.stop()
        except NotRecordingError:
            pass

    def _running_locked(self) -> bool:
        session = self._session
        return (
            session is not None
            and session.thread is not None
            and session.thread.is_alive()
            and session.result is None
        )

    def _record(self, session: _Session) -> None:
        partial = self._store.partial_path(session.name)
        writer: VideoWriter | None = None
        image: Frame | None = None
        error: str | None = None
        cap = final_frame_count(session.max_seconds, session.fps)
        try:
            while not session.stop_event.is_set():
                elapsed = self._clock() - session.started
                if elapsed >= session.max_seconds:
                    break
                try:
                    frame = self._camera.get_frame()
                except CameraUnavailableError as camera_error:
                    error = str(camera_error)
                    logger.error("recording %s: %s", session.name, error)
                    break
                image = render(frame.image, 1.0, session.max_width)
                if writer is None:
                    height, width = image.shape[:2]
                    writer = self._writer_factory(
                        partial, float(session.fps), (width, height)
                    )
                    if not writer.isOpened():
                        error = f"cannot create {partial.name}"
                        writer = None
                        break
                elapsed = self._clock() - session.started
                due = min(frames_due(elapsed, session.fps), cap)
                while session.frames < due:
                    writer.write(image)
                    session.frames += 1
                next_due = session.started + session.frames / session.fps
                self._sleep(max(0.0, next_due - self._clock()))
        finally:
            session.result = self._finish(session, writer, image, error)

    def _finish(
        self,
        session: _Session,
        writer: VideoWriter | None,
        image: Frame | None,
        error: str | None,
    ) -> RecordingResult:
        duration = min(
            self._clock() - session.started, float(session.max_seconds)
        )
        if writer is None or image is None:
            logger.error("recording %s wrote no file", session.name)
            return RecordingResult(
                session.name, 0.0, 0, 0, error or "no frame recorded"
            )
        target = final_frame_count(duration, session.fps)
        while session.frames < target:
            writer.write(image)
            session.frames += 1
        writer.release()
        path = self._store.finish(session.name)
        seconds = session.frames / session.fps
        logger.info(
            "recording %s stopped: %.2f s, %d frames",
            session.name,
            seconds,
            session.frames,
        )
        return RecordingResult(
            session.name, seconds, session.frames, path.stat().st_size, error
        )
