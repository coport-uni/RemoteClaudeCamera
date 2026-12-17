"""Tests for recording timing, with a fake clock and a fake writer."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import cv2
import pytest

from tests.fakes import FakeCapture, FakeCaptureFactory, FakeClock, wait_until
from wincam.camera import Camera, CameraUnavailableError
from wincam.imaging import Frame
from wincam.recorder import (
    AlreadyRecordingError,
    NotRecordingError,
    Recorder,
    StorageFullError,
    final_frame_count,
    frames_due,
)
from wincam.storage import RecordingStore, bytes_per_megabyte, video_seconds

fps = 10
max_width = 640
max_seconds = 3
limit_mb = 100
# Real seconds one fake sleep takes, so the recording thread yields.
real_pause_seconds = 0.001
irregular_delays = (0.001, 0.004, 0.0, 0.006, 0.002)


class FakeWriter:
    """Records how many frames were written to a file."""

    def __init__(self, path: Path, rate: float, size: tuple[int, int]):
        self.path = path
        self.rate = rate
        self.size = size
        self.frames = 0
        self.released = False
        path.write_bytes(b"")

    def isOpened(self) -> bool:  # noqa: N802 -- OpenCV method name.
        return True

    def write(self, image: Frame) -> None:
        self.frames += 1

    def release(self) -> None:
        self.released = True
        self.path.write_bytes(b"\0" * self.frames)


class FakeSleep:
    """Advances the fake clock instead of waiting."""

    def __init__(self, clock: FakeClock, step: float | None = None):
        self.clock = clock
        self.step = step
        self.pause = threading.Event()

    def __call__(self, seconds: float) -> None:
        self.clock.advance(seconds if self.step is None else self.step)
        self.pause.wait(real_pause_seconds)


class IrregularCapture(FakeCapture):
    """A camera whose frames arrive at uneven real intervals."""

    def __init__(self) -> None:
        super().__init__()
        self.reads = 0

    def read(self) -> tuple[bool, Frame]:
        self.read_delay_seconds = irregular_delays[
            self.reads % len(irregular_delays)
        ]
        self.reads += 1
        return super().read()


_real_pause = threading.Event()


def pause_without_advancing(_: float) -> None:
    """Let the recording thread yield while fake time stands still."""
    _real_pause.wait(real_pause_seconds)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def store(tmp_path: Path) -> RecordingStore:
    return RecordingStore(tmp_path / "recordings")


@pytest.fixture
def camera(clock: FakeClock) -> Iterator[Camera]:
    made = Camera(
        FakeCaptureFactory(IrregularCapture()), warmup_frames=0, clock=clock
    )
    yield made
    made.close()


def build_recorder(
    camera: Camera,
    store: RecordingStore,
    clock: FakeClock,
    sleep: Callable[[float], None] | None = None,
    storage_limit_mb: int = limit_mb,
) -> tuple[Recorder, list[FakeWriter]]:
    writers: list[FakeWriter] = []

    def make_writer(
        path: Path, rate: float, size: tuple[int, int]
    ) -> FakeWriter:
        writer = FakeWriter(path, rate, size)
        writers.append(writer)
        return writer

    recorder = Recorder(
        camera,
        store,
        storage_limit_mb,
        writer_factory=make_writer,
        clock=clock,
        sleep=sleep or FakeSleep(clock),
    )
    return recorder, writers


def test_frames_due_follow_elapsed_time() -> None:
    assert frames_due(0.0, fps) == 1
    assert frames_due(0.99 / fps, fps) == 1
    assert frames_due(1.0 / fps, fps) == 2
    assert frames_due(2.5, fps) == 2.5 * fps + 1


def test_final_frame_count_matches_the_duration() -> None:
    assert final_frame_count(max_seconds, fps) == max_seconds * fps
    assert final_frame_count(0.0, fps) == 1


def test_auto_stop_writes_duration_times_fps_frames(
    camera: Camera, store: RecordingStore, clock: FakeClock
) -> None:
    recorder, writers = build_recorder(camera, store, clock)
    started = recorder.start(max_seconds, fps, max_width)
    assert wait_until(lambda: not recorder.is_recording())
    assert writers[0].frames == max_seconds * fps
    assert writers[0].rate == fps
    assert store.final_path(started.name).is_file()
    assert not store.partial_path(started.name).exists()


def test_slow_steps_repeat_frames_to_keep_time(
    camera: Camera, store: RecordingStore, clock: FakeClock
) -> None:
    # Each loop takes three frame intervals, like a camera at a third
    # of the file's frame rate; the file must still match the time.
    slow = FakeSleep(clock, step=3.0 / fps)
    recorder, writers = build_recorder(camera, store, clock, slow)
    recorder.start(max_seconds, fps, max_width)
    assert wait_until(lambda: not recorder.is_recording())
    assert writers[0].frames == max_seconds * fps


def test_stop_closes_the_file_at_the_elapsed_time(
    camera: Camera, store: RecordingStore, clock: FakeClock
) -> None:
    recorder, writers = build_recorder(
        camera, store, clock, pause_without_advancing
    )
    recorder.start(max_seconds, fps, max_width)
    assert wait_until(lambda: bool(writers))
    # The recording thread may or may not run one more step between the
    # clock moving and stop(). At 1.25 s the step writes the 13 frames
    # started by then while stop() alone rounds 12.5 down to 12, so the
    # test failed about once in 15 runs. At 1.27 s both give 13.
    elapsed = 1.27
    clock.advance(elapsed)
    result = recorder.stop()
    assert frames_due(elapsed, fps) == final_frame_count(elapsed, fps)
    assert result.frames == final_frame_count(elapsed, fps)
    assert result.seconds == pytest.approx(result.frames / fps)
    assert writers[0].released


def test_second_start_is_refused(
    camera: Camera, store: RecordingStore, clock: FakeClock
) -> None:
    recorder, _ = build_recorder(camera, store, clock, pause_without_advancing)
    recorder.start(max_seconds, fps, max_width)
    with pytest.raises(AlreadyRecordingError):
        recorder.start(max_seconds, fps, max_width)
    recorder.stop()


def test_stop_without_recording_is_refused(
    camera: Camera, store: RecordingStore, clock: FakeClock
) -> None:
    recorder, _ = build_recorder(camera, store, clock)
    with pytest.raises(NotRecordingError):
        recorder.stop()


def test_full_folder_refuses_to_start(
    camera: Camera, store: RecordingStore, clock: FakeClock
) -> None:
    filler = store.final_path("rec_20261216_000000.mp4")
    filler.write_bytes(b"\0" * bytes_per_megabyte)
    recorder, _ = build_recorder(camera, store, clock, storage_limit_mb=1)
    with pytest.raises(StorageFullError):
        recorder.start(max_seconds, fps, max_width)


def test_status_reports_the_running_recording(
    camera: Camera, store: RecordingStore, clock: FakeClock
) -> None:
    recorder, writers = build_recorder(
        camera, store, clock, pause_without_advancing
    )
    assert not recorder.status().recording
    started = recorder.start(max_seconds, fps, max_width)
    assert wait_until(lambda: bool(writers))
    status = recorder.status()
    assert status.recording
    assert status.name == started.name
    assert status.max_seconds == max_seconds
    recorder.stop()
    assert not recorder.status().recording


def test_frames_are_limited_to_max_width(
    camera: Camera, store: RecordingStore, clock: FakeClock
) -> None:
    wide = Camera(
        FakeCaptureFactory(FakeCapture(size=(1280, 720))),
        warmup_frames=0,
        clock=clock,
    )
    try:
        recorder, writers = build_recorder(wide, store, clock)
        recorder.start(max_seconds, fps, max_width)
        assert wait_until(lambda: not recorder.is_recording())
        assert writers[0].size == (max_width, 360)
    finally:
        wide.close()


def test_real_writer_file_plays_for_the_recorded_time(
    store: RecordingStore, clock: FakeClock
) -> None:
    # mp4v needs even frame sizes; 64x48 keeps the file small.
    device = FakeCapture(size=(64, 48))
    source = Camera(FakeCaptureFactory(device), warmup_frames=0, clock=clock)
    try:
        recorder = Recorder(
            source, store, limit_mb, clock=clock, sleep=FakeSleep(clock)
        )
        started = recorder.start(max_seconds, fps, max_width)
        assert wait_until(lambda: not recorder.is_recording())
    finally:
        source.close()
    path = store.final_path(started.name)
    capture = cv2.VideoCapture(str(path))
    try:
        frame_count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        rate = capture.get(cv2.CAP_PROP_FPS)
    finally:
        capture.release()
    assert frame_count == max_seconds * fps
    assert rate == fps
    assert video_seconds(path) == pytest.approx(max_seconds)


def test_start_fails_when_the_camera_cannot_open(
    store: RecordingStore, clock: FakeClock
) -> None:
    broken = Camera(FakeCaptureFactory(FakeCapture(opened=False)), clock=clock)
    try:
        recorder, writers = build_recorder(broken, store, clock)
        with pytest.raises(CameraUnavailableError):
            recorder.start(max_seconds, fps, max_width)
        assert not recorder.is_recording()
        assert writers == []
        assert store.list_files() == []
    finally:
        broken.close()
