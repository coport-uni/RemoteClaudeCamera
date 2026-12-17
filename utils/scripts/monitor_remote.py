"""Check a wincam server at a fixed interval from the client machine.

Stage 8 runs this on the Claude Code machine for the reboot and sleep
checks (every 10 s) and for the 8 hour run (every 60 s). Each check runs
``tools/cam.py health`` and ``tools/cam.py snap`` as separate processes,
exactly as Claude Code does, and appends one CSV line that is flushed at
once, so the record survives the laptop rebooting or the monitor being
stopped.

Like ``cam.py`` it uses the Python standard library only and reads
``CAM_URL`` and ``CAM_TOKEN`` from the environment. Exit code 0 means
every check passed.
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TextIO

jpeg_magic = b"\xff\xd8"
command_timeout_seconds = 60.0
seconds_per_minute = 60.0
error_text_limit = 200
csv_columns = [
    "time",
    "check",
    "health_exit",
    "health_seconds",
    "snap_exit",
    "snap_seconds",
    "bytes",
    "ok",
    "error",
]

repository_root = Path(__file__).resolve().parents[2]
default_cam_path = repository_root / "tools" / "cam.py"


@dataclass
class CommandResult:
    """Outcome of one ``cam.py`` run."""

    exit_code: int
    seconds: float
    stdout: str
    stderr: str


Runner = Callable[[list[str]], CommandResult]


def run_cam(cam_path: Path) -> Runner:
    """Return a runner that starts ``cam.py`` with the given arguments."""

    def run(arguments: list[str]) -> CommandResult:
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                [sys.executable, str(cam_path), *arguments],
                capture_output=True,
                text=True,
                timeout=command_timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return CommandResult(
                -1, time.perf_counter() - started, "", "timed out"
            )
        return CommandResult(
            completed.returncode,
            time.perf_counter() - started,
            completed.stdout.strip(),
            completed.stderr.strip(),
        )

    return run


def check_once(
    run: Runner, folder: Path, number: int, now: Callable[[], datetime]
) -> dict[str, str]:
    """Run health and snap once; return the CSV row."""
    stamp = now().isoformat(timespec="seconds")
    health = run(["health"])
    target = folder / f"snap_{number:04d}.jpg"
    snap = run(["snap", str(target)])
    size = 0
    error = ""
    if snap.exit_code == 0:
        saved = Path(snap.stdout.split()[0])
        content = saved.read_bytes()
        size = len(content)
        if content[:2] != jpeg_magic:
            error = "not a JPEG"
    else:
        error = snap.stderr or snap.stdout
    if health.exit_code != 0 and not error:
        error = health.stderr or health.stdout
    ok = health.exit_code == 0 and snap.exit_code == 0 and not error
    return {
        "time": stamp,
        "check": str(number),
        "health_exit": str(health.exit_code),
        "health_seconds": f"{health.seconds:.3f}",
        "snap_exit": str(snap.exit_code),
        "snap_seconds": f"{snap.seconds:.3f}",
        "bytes": str(size),
        "ok": "1" if ok else "0",
        "error": error[:error_text_limit].replace("\n", " "),
    }


def monitor(
    run: Runner,
    folder: Path,
    output: TextIO,
    interval_seconds: float,
    count: int,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = datetime.now,
) -> tuple[int, int]:
    """Run ``count`` checks ``interval_seconds`` apart.

    Checks are scheduled from the start time, so a slow check does not
    push the later ones back.

    Returns:
        The number of checks and of failed checks.
    """
    writer = csv.DictWriter(output, fieldnames=csv_columns)
    writer.writeheader()
    output.flush()
    started = clock()
    failures = 0
    for number in range(1, count + 1):
        due = started + (number - 1) * interval_seconds
        sleep(max(0.0, due - clock()))
        row = check_once(run, folder, number, now)
        writer.writerow(row)
        output.flush()
        if row["ok"] != "1":
            failures += 1
    return count, failures


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(
        description="Check a wincam server at a fixed interval."
    )
    parser.add_argument("--out", type=Path, default=Path("out") / "monitor")
    parser.add_argument("--interval", type=float, default=seconds_per_minute)
    parser.add_argument(
        "--minutes", type=float, required=True, help="how long to run"
    )
    parser.add_argument("--cam", type=Path, default=default_cam_path)
    return parser


def main(argv: list[str]) -> int:
    """Run the checks, write ``checks.csv``, print a summary."""
    arguments = build_parser().parse_args(argv)
    folder = arguments.out / time.strftime("%Y%m%d_%H%M%S")
    folder.mkdir(parents=True, exist_ok=False)
    count = max(
        1, round(arguments.minutes * seconds_per_minute / arguments.interval)
    )
    csv_path = folder / "checks.csv"
    print(f"{count} checks every {arguments.interval:g} s into {csv_path}")
    with csv_path.open("x", newline="", encoding="utf-8") as output:
        total, failures = monitor(
            run_cam(arguments.cam), folder, output, arguments.interval, count
        )
    print(f"{total} checks, {failures} failed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
