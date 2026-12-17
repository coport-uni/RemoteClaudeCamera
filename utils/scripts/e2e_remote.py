"""Full round trip against a wincam server from the client machine.

Stage 6 and stage 8 of the spec run this on the Claude Code machine. It
drives ``tools/cam.py`` exactly as Claude Code does, one process per
command, and checks what comes back:

1. ``cam.py health`` exits 0.
2. ``cam.py snap`` runs ``--snaps`` times; every file is a JPEG, and the
   median wall time per command is reported.
3. ``cam.py record --seconds N`` exits 0 and the mp4 header says the
   file lasts N seconds within the spec's 10 % tolerance.
4. If ``ffmpeg`` is on ``PATH``, it decodes the whole file without an
   error. That is the playback check.

Like ``cam.py`` it uses the Python standard library only and reads
``CAM_URL`` and ``CAM_TOKEN`` from the environment. Exit code 0 means
every check passed.
"""

from __future__ import annotations

import argparse
import shutil
import statistics
import struct
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

jpeg_magic = b"\xff\xd8"
duration_tolerance = 0.10
default_snaps = 10
default_record_seconds = 10
# cam.py record waits for the recording plus its own grace period, and
# the download of a 10 s clip is a few MB; leave room for both.
record_timeout_margin_seconds = 60.0
command_timeout_seconds = 60.0
box_header_size = 8
large_box_header_size = 16
mvhd_v0_timing = ">II"
mvhd_v1_timing = ">IQ"
mvhd_v0_timing_offset = 12
mvhd_v1_timing_offset = 20
container_boxes = (b"moov",)

repository_root = Path(__file__).resolve().parents[2]
default_cam_path = repository_root / "tools" / "cam.py"


@dataclass
class CommandResult:
    """Outcome of one ``cam.py`` run."""

    exit_code: int
    seconds: float
    stdout: str
    stderr: str

    def saved_path(self) -> Path:
        """Return the file path ``cam.py`` printed first."""
        return Path(self.stdout.split()[0])


def run_cam(
    cam_path: Path, arguments: list[str], timeout: float
) -> CommandResult:
    """Run ``cam.py`` once and time it from process start to exit."""
    started = time.perf_counter()
    completed = subprocess.run(
        [sys.executable, str(cam_path), *arguments],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return CommandResult(
        exit_code=completed.returncode,
        seconds=time.perf_counter() - started,
        stdout=completed.stdout.strip(),
        stderr=completed.stderr.strip(),
    )


def mp4_duration_seconds(path: Path) -> float:
    """Read the movie duration from the ``mvhd`` box of an mp4 file.

    Raises:
        ValueError: If the file has no readable ``moov/mvhd`` box.
    """
    data = path.read_bytes()
    return _find_mvhd_duration(data, 0, len(data))


def _find_mvhd_duration(data: bytes, start: int, end: int) -> float:
    position = start
    while position + box_header_size <= end:
        size, kind = struct.unpack_from(">I4s", data, position)
        header = box_header_size
        if size == 1:
            (size,) = struct.unpack_from(">Q", data, position + header)
            header = large_box_header_size
        elif size == 0:
            size = end - position
        if size < header or position + size > end:
            break
        body = position + header
        if kind == b"mvhd":
            return _mvhd_duration(data, body)
        if kind in container_boxes:
            return _find_mvhd_duration(data, body, position + size)
        position += size
    raise ValueError("no moov/mvhd box")


def _mvhd_duration(data: bytes, body: int) -> float:
    version = data[body]
    if version == 1:
        timescale, duration = struct.unpack_from(
            mvhd_v1_timing, data, body + mvhd_v1_timing_offset
        )
    else:
        timescale, duration = struct.unpack_from(
            mvhd_v0_timing, data, body + mvhd_v0_timing_offset
        )
    if timescale == 0:
        raise ValueError("mvhd timescale is 0")
    return float(duration) / float(timescale)


def decode_with_ffmpeg(path: Path) -> str:
    """Decode the whole file; return "skipped", "ok" or the error text."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return "skipped (no ffmpeg on PATH)"
    completed = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(path), "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode == 0 and not completed.stderr.strip():
        return "ok"
    return f"failed: {completed.stderr.strip()[:200]}"


def report(name: str, passed: bool, detail: str) -> bool:
    """Print one check line and return whether it passed."""
    print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")
    return passed


def check_health(cam_path: Path) -> bool:
    """Run ``cam.py health``."""
    result = run_cam(cam_path, ["health"], command_timeout_seconds)
    detail = result.stdout or result.stderr
    return report(
        "health",
        result.exit_code == 0,
        f"exit {result.exit_code}, {result.seconds:.3f} s, {detail}",
    )


def check_snaps(cam_path: Path, folder: Path, count: int) -> bool:
    """Run ``cam.py snap`` ``count`` times and report the median time."""
    timings: list[float] = []
    failures: list[str] = []
    for index in range(count):
        target = folder / f"snap_{index + 1:02d}.jpg"
        result = run_cam(
            cam_path, ["snap", str(target)], command_timeout_seconds
        )
        timings.append(result.seconds)
        if result.exit_code != 0:
            failures.append(
                f"#{index + 1} exit {result.exit_code} {result.stderr}"
            )
            continue
        if result.saved_path().read_bytes()[:2] != jpeg_magic:
            failures.append(f"#{index + 1} not a JPEG")
    print("snap seconds: " + ", ".join(f"{value:.3f}" for value in timings))
    detail = (
        f"{count - len(failures)}/{count} ok, median "
        f"{statistics.median(timings):.3f} s, min {min(timings):.3f} s, "
        f"max {max(timings):.3f} s"
    )
    for failure in failures:
        print("  " + failure)
    return report("snap", not failures, detail)


def check_record(cam_path: Path, folder: Path, seconds: int) -> bool:
    """Record, download, and check the length and playback."""
    target = folder / "clip.mp4"
    timeout = seconds + record_timeout_margin_seconds
    result = run_cam(
        cam_path, ["record", str(target), "--seconds", str(seconds)], timeout
    )
    if result.exit_code != 0:
        return report(
            "record", False, f"exit {result.exit_code}, {result.stderr}"
        )
    path = result.saved_path()
    report(
        "record", True, f"{result.seconds:.3f} s round trip, {result.stdout}"
    )
    duration = mp4_duration_seconds(path)
    error = abs(duration - seconds) / seconds
    length_ok = report(
        "length",
        error <= duration_tolerance,
        f"{duration:.3f} s for {seconds} s requested ({error:.1%} off)",
    )
    playback = decode_with_ffmpeg(path)
    playback_ok = report(
        "playback", not playback.startswith("failed"), playback
    )
    return length_ok and playback_ok


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(
        description="Full round trip against a wincam server."
    )
    parser.add_argument("--out", type=Path, default=Path("out") / "e2e")
    parser.add_argument("--snaps", type=int, default=default_snaps)
    parser.add_argument(
        "--record-seconds", type=int, default=default_record_seconds
    )
    parser.add_argument("--cam", type=Path, default=default_cam_path)
    return parser


def main(argv: list[str]) -> int:
    """Run every check; return 0 only if all passed."""
    arguments = build_parser().parse_args(argv)
    folder = arguments.out / time.strftime("%Y%m%d_%H%M%S")
    folder.mkdir(parents=True, exist_ok=False)
    print(f"output folder: {folder}")
    results = [check_health(arguments.cam)]
    if results[0]:
        results.append(check_snaps(arguments.cam, folder, arguments.snaps))
        results.append(
            check_record(arguments.cam, folder, arguments.record_seconds)
        )
    passed = all(results)
    print("ALL PASSED" if passed else "SOME CHECKS FAILED")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
