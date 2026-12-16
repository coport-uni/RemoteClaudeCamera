"""Measure how OpenCV handles this laptop's webcam (spec stage 1).

The numbers this script prints decide the defaults of ``CAM_BACKEND``,
``CAM_WARMUP_FRAMES`` and the recording codec. Run it on the laptop with
a person present, because it opens the webcam:

    uv run python utils/scripts/probe_camera.py

``--writer-only`` skips the camera and checks only that the installed
OpenCV package can write and re-read video files, using synthetic frames.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

Frame = npt.NDArray[np.uint8]

backend_ids = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF}
requested_width = 1920
requested_height = 1080
fps_sample_frames = 100
brightness_sample_frames = 10
clip_seconds = 3
clip_fps = 15
default_output_dir = Path("out/probe")

# Each entry is (label, fourcc, file extension). mp4v in .mp4 is the
# preferred format; MJPG in .avi is the fallback named in the spec.
writer_formats = [
    ("mp4v_mp4", "mp4v", ".mp4"),
    ("avc1_mp4", "avc1", ".mp4"),
    ("mjpg_avi", "MJPG", ".avi"),
]


@dataclass
class WriterResult:
    """Outcome of writing one clip and reading it back."""

    label: str
    opened: bool
    frames_written: int
    frames_read: int
    bytes_on_disk: int
    path: Path


@dataclass
class BackendResult:
    """Measurements for one OpenCV capture backend."""

    backend: str
    opened: bool
    open_seconds: float = 0.0
    first_frame_seconds: float | None = None
    actual_size: tuple[int, int] | None = None
    measured_fps: float | None = None
    brightness: list[float] = field(default_factory=list)
    writers: list[WriterResult] = field(default_factory=list)
    snapshot: Path | None = None


def write_clip(
    frames: list[Frame], label: str, fourcc: str, path: Path
) -> WriterResult:
    """Write frames to a video file and count the frames read back.

    Args:
        frames: Frames of identical size in BGR order.
        label: Short name of the format, used in the report.
        fourcc: Four-character codec code passed to OpenCV.
        path: Output file path.

    Returns:
        The write and read-back counts for the report.
    """
    height, width = frames[0].shape[:2]
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter.fourcc(*fourcc),
        float(clip_fps),
        (width, height),
    )
    opened = bool(writer.isOpened())
    written = 0
    if opened:
        for frame in frames:
            writer.write(frame)
            written += 1
    writer.release()
    frames_read = count_frames(path) if path.exists() else 0
    size = path.stat().st_size if path.exists() else 0
    return WriterResult(label, opened, written, frames_read, size, path)


def count_frames(path: Path) -> int:
    """Count the frames OpenCV can decode from a video file."""
    capture = cv2.VideoCapture(str(path))
    count = 0
    while True:
        ok, _ = capture.read()
        if not ok:
            break
        count += 1
    capture.release()
    return count


def make_synthetic_frames(count: int) -> list[Frame]:
    """Build frames with a moving bar so a codec cannot skip them."""
    width, height = 640, 480
    bar_width = 40
    frames: list[Frame] = []
    for index in range(count):
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        left = (index * bar_width) % width
        frame[:, left : left + bar_width] = 255
        frames.append(frame)
    return frames


def check_writers(
    frames: list[Frame], output_dir: Path, tag: str
) -> list[WriterResult]:
    """Try every candidate video format with the given frames."""
    results = []
    for label, fourcc, extension in writer_formats:
        path = output_dir / f"{tag}_{label}{extension}"
        results.append(write_clip(frames, label, fourcc, path))
    return results


def probe_backend(name: str, index: int, output_dir: Path) -> BackendResult:
    """Run the six spec measurements against one capture backend."""
    started = time.perf_counter()
    capture = cv2.VideoCapture(index, backend_ids[name])
    opened = bool(capture.isOpened())
    result = BackendResult(name, opened, time.perf_counter() - started)
    if not opened:
        capture.release()
        return result

    capture.set(cv2.CAP_PROP_FRAME_WIDTH, requested_width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, requested_height)

    first_started = time.perf_counter()
    ok, frame = capture.read()
    if not ok:
        capture.release()
        return result
    result.first_frame_seconds = time.perf_counter() - first_started
    result.actual_size = (
        int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
        int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
    )

    result.brightness.append(float(frame.mean()))
    for _ in range(brightness_sample_frames - 1):
        ok, frame = capture.read()
        if ok:
            result.brightness.append(float(frame.mean()))

    fps_started = time.perf_counter()
    read_count = 0
    for _ in range(fps_sample_frames):
        ok, _ = capture.read()
        if ok:
            read_count += 1
    elapsed = time.perf_counter() - fps_started
    result.measured_fps = read_count / elapsed if elapsed > 0 else None

    clip_frames: list[Frame] = []
    clip_started = time.perf_counter()
    while time.perf_counter() - clip_started < clip_seconds:
        ok, frame = capture.read()
        if ok:
            clip_frames.append(np.asarray(frame, dtype=np.uint8))
    capture.release()

    snapshot = output_dir / f"{name}_snapshot.jpg"
    if clip_frames and cv2.imwrite(str(snapshot), clip_frames[-1]):
        result.snapshot = snapshot
    if clip_frames:
        result.writers = check_writers(clip_frames, output_dir, name)
    return result


def format_seconds(value: float | None) -> str:
    """Format a duration in seconds for the report table."""
    return "-" if value is None else f"{value:.3f}"


def print_backend_report(results: list[BackendResult]) -> None:
    """Print the measurements as Markdown for docs/verification."""
    print("| Backend | Opened | Open s | First frame s | Size | FPS |")
    print("|---|---|---|---|---|---|")
    for result in results:
        size = (
            "-"
            if result.actual_size is None
            else f"{result.actual_size[0]}x{result.actual_size[1]}"
        )
        fps = (
            "-" if result.measured_fps is None else f"{result.measured_fps:.1f}"
        )
        print(
            f"| {result.backend} | {result.opened}"
            f" | {format_seconds(result.open_seconds)}"
            f" | {format_seconds(result.first_frame_seconds)}"
            f" | {size} | {fps} |"
        )
    print()
    for result in results:
        levels = ", ".join(f"{level:.0f}" for level in result.brightness)
        print(f"Brightness of first frames, {result.backend}: {levels}")
        if result.snapshot is not None:
            print(f"Snapshot, {result.backend}: {result.snapshot}")
    print()
    for result in results:
        print_writer_report(result.writers, result.backend)


def print_writer_report(results: list[WriterResult], tag: str) -> None:
    """Print the video writer checks as Markdown."""
    if not results:
        return
    print(f"Video writer, {tag}:")
    print()
    print("| Format | Opened | Written | Read back | Bytes | File |")
    print("|---|---|---|---|---|---|")
    for result in results:
        print(
            f"| {result.label} | {result.opened} | {result.frames_written}"
            f" | {result.frames_read} | {result.bytes_on_disk}"
            f" | {result.path.as_posix()} |"
        )
    print()


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--index", type=int, default=0, help="camera number")
    parser.add_argument(
        "--backends",
        nargs="+",
        choices=sorted(backend_ids),
        default=sorted(backend_ids),
    )
    parser.add_argument("--output", type=Path, default=default_output_dir)
    parser.add_argument(
        "--writer-only",
        action="store_true",
        help="skip the camera and test video writing with synthetic frames",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """Run the probe and print a Markdown report."""
    arguments = parse_arguments(argv)
    output_dir: Path = arguments.output
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"OpenCV {cv2.__version__}")
    print()
    if arguments.writer_only:
        frames = make_synthetic_frames(clip_seconds * clip_fps)
        print_writer_report(
            check_writers(frames, output_dir, "synthetic"), "synthetic"
        )
        return 0
    results = [
        probe_backend(name, arguments.index, output_dir)
        for name in arguments.backends
    ]
    print_backend_report(results)
    return 0 if any(result.opened for result in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
