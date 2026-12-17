"""The client-side monitor of ``utils/scripts/monitor_remote.py``."""

from __future__ import annotations

import ast
import csv
import io
import sys
from datetime import datetime
from pathlib import Path

from tests.fakes import FakeClock
from utils.scripts import monitor_remote
from utils.scripts.monitor_remote import CommandResult

jpeg = b"\xff\xd8" + b"\x00" * 10
interval_seconds = 60.0
check_count = 4
failing_check = 3
fixed_time = datetime(2026, 12, 17, 12, 0, 0)


class FakeCam:
    """Answers health and snap; the snap of ``failing_check`` fails."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.calls: list[tuple[float, list[str]]] = []
        self.snaps = 0

    def __call__(self, arguments: list[str]) -> CommandResult:
        self.calls.append((self.clock(), arguments))
        if arguments[0] == "health":
            return CommandResult(0, 0.1, "ok: laptop", "")
        self.snaps += 1
        if self.snaps == failing_check:
            return CommandResult(3, 10.0, "", "cam.py: cannot reach server")
        path = Path(arguments[1])
        path.write_bytes(jpeg)
        return CommandResult(0, 0.2, f"{path} {len(jpeg)} bytes", "")


def test_checks_are_scheduled_and_recorded(tmp_path: Path) -> None:
    clock = FakeClock(start=0.0)
    cam = FakeCam(clock)
    output = io.StringIO()
    total, failures = monitor_remote.monitor(
        cam,
        tmp_path,
        output,
        interval_seconds,
        check_count,
        clock,
        clock.advance,
        lambda: fixed_time,
    )
    assert (total, failures) == (check_count, 1)
    health_times = [at for at, args in cam.calls if args[0] == "health"]
    assert health_times == [
        number * interval_seconds for number in range(check_count)
    ]
    rows = list(csv.DictReader(io.StringIO(output.getvalue())))
    assert [row["ok"] for row in rows] == ["1", "1", "0", "1"]
    assert rows[failing_check - 1]["snap_exit"] == "3"
    assert "cannot reach" in rows[failing_check - 1]["error"]
    assert rows[0]["bytes"] == str(len(jpeg))
    assert rows[0]["time"] == fixed_time.isoformat(timespec="seconds")


def test_imports_standard_library_only() -> None:
    path = Path(monitor_remote.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= sys.stdlib_module_names
