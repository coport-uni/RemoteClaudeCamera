"""Tests for the capture thread with a fake device and a fake clock."""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from tests.fakes import (
    FakeCapture,
    FakeCaptureFactory,
    FakeClock,
    read_frame_number,
    wait_until,
)
from wincam.camera import Camera, CameraUnavailableError

warmup_frames = 3
idle_close_seconds = 30.0
max_read_failures = 4
short_timeout_seconds = 0.2
fast_failure_seconds = 1.0
settle_seconds = 0.05


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


def build_camera(
    factory: FakeCaptureFactory,
    clock: FakeClock,
    idle_seconds: float = idle_close_seconds,
) -> Camera:
    return Camera(
        capture_factory=factory,
        warmup_frames=warmup_frames,
        idle_close_seconds=idle_seconds,
        frame_timeout_seconds=fast_failure_seconds,
        max_read_failures=max_read_failures,
        clock=clock,
    )


@pytest.fixture
def cameras() -> Iterator[list[Camera]]:
    """Collect cameras made in a test and close them afterwards."""
    made: list[Camera] = []
    yield made
    for camera in made:
        camera.close()


def test_first_frame_comes_after_the_warmup_frames(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    camera = build_camera(FakeCaptureFactory(), clock)
    cameras.append(camera)
    frame = camera.get_frame()
    assert read_frame_number(frame.image) > warmup_frames


def test_each_request_gets_a_newer_frame(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    camera = build_camera(FakeCaptureFactory(), clock)
    cameras.append(camera)
    first = camera.get_frame()
    time.sleep(settle_seconds)
    second = camera.get_frame()
    assert second.sequence > first.sequence
    assert read_frame_number(second.image) > read_frame_number(first.image)


def test_frame_reports_its_size_and_time(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    camera = build_camera(FakeCaptureFactory(), clock)
    cameras.append(camera)
    before = time.time()
    frame = camera.get_frame()
    height, width = frame.image.shape[:2]
    assert frame.size == (width, height)
    assert before <= frame.captured_at <= time.time()


def test_open_failure_is_reported_without_waiting(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    factory = FakeCaptureFactory(FakeCapture(opened=False))
    camera = build_camera(factory, clock)
    cameras.append(camera)
    started = time.monotonic()
    with pytest.raises(CameraUnavailableError, match="cannot open the camera"):
        camera.get_frame()
    assert time.monotonic() - started < fast_failure_seconds
    assert factory.opened[0].released


def test_factory_exception_is_reported(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    def broken_factory() -> FakeCapture:
        raise OSError("driver error")

    camera = Camera(broken_factory, clock=clock)
    cameras.append(camera)
    with pytest.raises(CameraUnavailableError, match="driver error"):
        camera.get_frame()


def test_camera_recovers_on_the_next_request_after_a_failure(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    factory = FakeCaptureFactory(FakeCapture(opened=False))
    camera = build_camera(factory, clock)
    cameras.append(camera)
    with pytest.raises(CameraUnavailableError):
        camera.get_frame()
    assert camera.get_frame().sequence >= 1
    assert len(factory.opened) == 2


def test_read_failures_reopen_the_camera_once(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    good_reads_before_failure = warmup_frames + 2
    failing = FakeCapture(good_reads=good_reads_before_failure)
    factory = FakeCaptureFactory(failing)
    camera = build_camera(factory, clock)
    cameras.append(camera)
    camera.get_frame()
    assert wait_until(lambda: len(factory.opened) == 2)
    assert failing.released
    frames_from_first_device = good_reads_before_failure - warmup_frames
    assert camera.get_frame().sequence > frames_from_first_device


def test_failures_after_reopening_are_an_error(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    factory = FakeCaptureFactory(
        FakeCapture(good_reads=warmup_frames),
        FakeCapture(good_reads=warmup_frames),
    )
    camera = build_camera(factory, clock)
    cameras.append(camera)
    with pytest.raises(CameraUnavailableError, match="stopped delivering"):
        camera.get_frame()
    assert len(factory.opened) == 2


def test_no_frame_in_time_is_an_error(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    slow = FakeCapture(read_delay_seconds=short_timeout_seconds * 2)
    camera = Camera(FakeCaptureFactory(slow), warmup_frames=0, clock=clock)
    cameras.append(camera)
    with pytest.raises(CameraUnavailableError, match="no frame"):
        camera.get_frame(timeout=short_timeout_seconds)


open_timeout_seconds = 2.0
# Longer than the frame timeout, shorter than the open timeout: the
# stage 8 run saw opens of 5.3 s and 11.9 s against a 5 s frame timeout.
slow_open_seconds = short_timeout_seconds * 3


def test_slow_open_does_not_use_up_the_frame_timeout(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    factory = FakeCaptureFactory(open_delay_seconds=slow_open_seconds)
    camera = Camera(
        factory,
        warmup_frames=0,
        frame_timeout_seconds=short_timeout_seconds,
        open_timeout_seconds=open_timeout_seconds,
        clock=clock,
    )
    cameras.append(camera)
    started = time.monotonic()
    frame = camera.get_frame()
    # The open alone outlasted the frame timeout; time.monotonic ticks
    # in about 16 ms steps on Windows, so compare with that timeout.
    assert time.monotonic() - started > short_timeout_seconds
    assert frame.sequence >= 1


def test_open_slower_than_the_open_timeout_is_an_error(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    factory = FakeCaptureFactory(open_delay_seconds=slow_open_seconds)
    camera = Camera(
        factory,
        warmup_frames=0,
        frame_timeout_seconds=open_timeout_seconds,
        open_timeout_seconds=short_timeout_seconds,
        clock=clock,
    )
    cameras.append(camera)
    started = time.monotonic()
    with pytest.raises(CameraUnavailableError, match="did not open within"):
        camera.get_frame()
    assert time.monotonic() - started < slow_open_seconds


def test_idle_camera_closes_and_reopens_on_request(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    factory = FakeCaptureFactory()
    camera = build_camera(factory, clock)
    cameras.append(camera)
    camera.get_frame()
    assert camera.is_open
    clock.advance(idle_close_seconds)
    assert wait_until(lambda: not camera.is_open)
    assert factory.opened[0].released
    camera.get_frame()
    assert camera.is_open
    assert len(factory.opened) == 2


def test_requests_keep_the_camera_open(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    camera = build_camera(FakeCaptureFactory(), clock)
    cameras.append(camera)
    camera.get_frame()
    clock.advance(idle_close_seconds / 2)
    camera.get_frame()
    clock.advance(idle_close_seconds / 2)
    time.sleep(settle_seconds)
    assert camera.is_open


def test_zero_idle_time_never_closes(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    camera = build_camera(FakeCaptureFactory(), clock, idle_seconds=0)
    cameras.append(camera)
    camera.get_frame()
    clock.advance(idle_close_seconds * 100)
    time.sleep(settle_seconds)
    assert camera.is_open


def test_close_releases_the_device(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    factory = FakeCaptureFactory()
    camera = build_camera(factory, clock)
    camera.get_frame()
    camera.close()
    assert not camera.is_open
    assert factory.opened[0].released


laptop_modes = ((640, 480), (1280, 720))
release_delay_seconds = 0.2


def test_probe_lists_accepted_sizes_and_restores_the_mode(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    device = FakeCapture(size=(1280, 720), modes=laptop_modes)
    camera = build_camera(FakeCaptureFactory(device), clock)
    cameras.append(camera)
    assert camera.supported_sizes() == list(laptop_modes)
    assert device.size == (1280, 720)
    assert camera.get_frame().size == (1280, 720)


def test_probe_runs_once(clock: FakeClock, cameras: list[Camera]) -> None:
    device = FakeCapture(size=(1280, 720), modes=laptop_modes)
    camera = build_camera(FakeCaptureFactory(device), clock)
    cameras.append(camera)
    camera.supported_sizes()
    sets_after_first_probe = device.set_count
    assert camera.supported_sizes() == list(laptop_modes)
    assert device.set_count == sets_after_first_probe


def test_probe_reports_a_camera_that_cannot_open(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    factory = FakeCaptureFactory(FakeCapture(opened=False))
    camera = build_camera(factory, clock)
    cameras.append(camera)
    with pytest.raises(CameraUnavailableError):
        camera.supported_sizes()


def test_last_frame_size_is_known_after_a_frame(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    camera = build_camera(FakeCaptureFactory(), clock)
    cameras.append(camera)
    assert camera.last_frame_size is None
    frame = camera.get_frame()
    assert camera.last_frame_size == frame.size


def test_request_during_idle_close_still_gets_a_frame(
    clock: FakeClock, cameras: list[Camera]
) -> None:
    slow_release = FakeCapture(release_delay_seconds=release_delay_seconds)
    camera = build_camera(FakeCaptureFactory(slow_release), clock)
    cameras.append(camera)
    camera.get_frame()
    clock.advance(idle_close_seconds)
    # The thread sees the idle time within one read and then spends
    # release_delay_seconds in release(); this request arrives during it.
    time.sleep(release_delay_seconds / 4)
    assert camera.is_open
    started = time.monotonic()
    camera.get_frame(timeout=fast_failure_seconds)
    assert time.monotonic() - started < fast_failure_seconds
