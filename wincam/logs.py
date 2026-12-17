"""Log file for the server: size-rotated, old files moved, never deleted.

The server runs unattended from the Task Scheduler (stage 8), often with
no console, so everything it logs goes to ``logs/wincam.log``. When that
file reaches the size limit it is moved to ``logs/archive/`` under a
timestamped name and a new file is started. Archived logs are never
removed by the server; clearing them is left to a person, as for every
other file of this project.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

log_file_name = "wincam.log"
archive_folder_name = "archive"
archive_stem = "wincam"
bytes_per_megabyte = 1024 * 1024
log_format = "%(asctime)s %(levelname)s %(name)s: %(message)s"
max_archive_names = 10000


def local_stamp() -> str:
    """Local time as ``YYYYMMDD_HHMMSS`` for archive names."""
    return time.strftime("%Y%m%d_%H%M%S")


class ArchivingFileHandler(logging.handlers.RotatingFileHandler):
    """A rotating log file whose full files move to an archive folder.

    The standard handler renames old files to ``.1``, ``.2`` and deletes
    the oldest; this one moves each full file to
    ``archive/wincam_YYYYMMDD_HHMMSS.log`` and keeps them all.

    Args:
        path: The live log file.
        max_bytes: Size at which the file is moved away.
        stamp: Returns the time part of archive names; tests pass a
            fixed one.
    """

    def __init__(
        self,
        path: Path,
        max_bytes: int,
        stamp: Callable[[], str] = local_stamp,
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        super().__init__(path, maxBytes=max_bytes, encoding="utf-8")
        self.archive_dir = path.parent / archive_folder_name
        self.stamp = stamp

    def archive_path(self) -> Path:
        """A free name in the archive folder for the current file."""
        stamp = self.stamp()
        for number in range(max_archive_names):
            suffix = "" if number == 0 else f"_{number}"
            candidate = self.archive_dir / f"{archive_stem}_{stamp}{suffix}.log"
            if not candidate.exists():
                return candidate
        raise OSError(f"no free archive name for {stamp}")

    def doRollover(self) -> None:  # noqa: N802 - name set by logging
        """Move the full file to the archive and start a new one."""
        if self.stream:
            self.stream.close()
            self.stream = None
        current = Path(self.baseFilename)
        if current.exists() and current.stat().st_size > 0:
            self.archive_dir.mkdir(parents=True, exist_ok=True)
            # rename() refuses an existing target on Windows; archive_path
            # already picked a free name.
            current.rename(self.archive_path())
        self.stream = self._open()


def configure_logging(
    level: str, log_dir: Path, max_megabytes: int
) -> ArchivingFileHandler:
    """Send all log records to the log file, and to stderr when there is one.

    ``pythonw.exe`` has no stderr (``sys.stderr`` is None), so the
    console handler is added only when a console exists.

    Returns:
        The file handler, so callers and tests can find the file.
    """
    file_handler = ArchivingFileHandler(
        log_dir / log_file_name, max_megabytes * bytes_per_megabyte
    )
    formatter = logging.Formatter(log_format)
    file_handler.setFormatter(formatter)
    handlers: list[logging.Handler] = [file_handler]
    console: TextIO | None = sys.stderr
    if console is not None:
        console_handler = logging.StreamHandler(console)
        console_handler.setFormatter(formatter)
        handlers.append(console_handler)
    logging.basicConfig(level=level.upper(), handlers=handlers, force=True)
    return file_handler
