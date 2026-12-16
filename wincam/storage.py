"""The recording folder: names, listing, size limit and archiving.

Files are never deleted (spec §5, common rules §1.1). Cleaning up means
moving a file into ``archive/``; a file left unfinished by a crash is
moved into ``incomplete/`` when the server starts.

A recording is written as ``rec_YYYYMMDD_HHMMSS.part.mp4`` and renamed
to ``rec_YYYYMMDD_HHMMSS.mp4`` once it is closed, so a leftover
``.part.mp4`` file always means the writer never finished.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import cv2

logger = logging.getLogger(__name__)

name_pattern = re.compile(r"^rec_[0-9]{8}_[0-9]{6}\.mp4$")
name_time_format = "rec_%Y%m%d_%H%M%S.mp4"
partial_suffix = ".part.mp4"
final_suffix = ".mp4"
archive_folder = "archive"
incomplete_folder = "incomplete"
bytes_per_megabyte = 1024 * 1024


class InvalidNameError(ValueError):
    """The name is not ``rec_YYYYMMDD_HHMMSS.mp4``."""


class ArchiveExistsError(FileExistsError):
    """``archive/`` already holds a file with that name."""


@dataclass(frozen=True)
class RecordingFile:
    """One finished recording in the folder.

    Attributes:
        name: File name, ``rec_YYYYMMDD_HHMMSS.mp4``.
        bytes: File size.
        created_at: Modification time, seconds since the Unix epoch.
        seconds: Playing time, or ``None`` if the file cannot be read.
    """

    name: str
    bytes: int
    created_at: float
    seconds: float | None


def check_name(name: str) -> str:
    """Return the name if it is a valid recording name.

    Only ``rec_`` + date + time + ``.mp4`` is accepted, so a request can
    never reach a path outside the recording folder.

    Raises:
        InvalidNameError: For any other name.
    """
    if not name_pattern.fullmatch(name):
        raise InvalidNameError(f"not a recording name: {name!r}")
    return name


def video_seconds(path: Path) -> float | None:
    """Return a video's playing time from its frame count and rate."""
    capture = cv2.VideoCapture(str(path))
    try:
        frames = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        rate = capture.get(cv2.CAP_PROP_FPS)
    finally:
        capture.release()
    if frames <= 0 or rate <= 0:
        return None
    return float(frames / rate)


class RecordingStore:
    """Files in the recording folder.

    Args:
        root: The recording folder (``CAM_RECORD_DIR``); created if
            missing.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.archive_dir = root / archive_folder
        self.incomplete_dir = root / incomplete_folder
        self.root.mkdir(parents=True, exist_ok=True)

    def new_name(self, now: datetime) -> str:
        """Pick a free name for a recording that starts at ``now``.

        Two recordings started within the same second get consecutive
        seconds, so no name is reused.
        """
        moment = now.replace(microsecond=0)
        while True:
            name = moment.strftime(name_time_format)
            if not self._name_taken(name):
                return name
            moment += timedelta(seconds=1)

    def partial_path(self, name: str) -> Path:
        """Path a recording is written to before it is closed."""
        stem = check_name(name).removesuffix(final_suffix)
        return self.root / f"{stem}{partial_suffix}"

    def final_path(self, name: str) -> Path:
        """Path of a finished recording."""
        return self.root / check_name(name)

    def finish(self, name: str) -> Path:
        """Rename a closed recording from its partial to its final name."""
        final = self.final_path(name)
        self.partial_path(name).rename(final)
        return final

    def find(self, name: str) -> Path:
        """Return the path of an existing finished recording.

        Raises:
            InvalidNameError: If the name is not a recording name.
            FileNotFoundError: If there is no such recording.
        """
        path = self.final_path(name)
        if not path.is_file():
            raise FileNotFoundError(name)
        return path

    def list_files(self) -> list[RecordingFile]:
        """Finished recordings, newest first; archived ones excluded."""
        files = []
        for path in self.root.iterdir():
            if not (path.is_file() and name_pattern.fullmatch(path.name)):
                continue
            stat = path.stat()
            files.append(
                RecordingFile(
                    path.name, stat.st_size, stat.st_mtime, video_seconds(path)
                )
            )
        return sorted(files, key=lambda file: file.name, reverse=True)

    def used_bytes(self) -> int:
        """Size of the recordings that count against the limit.

        Finished and unfinished recordings in the folder count; moving a
        file to ``archive/`` frees its share, which is how spec §5 lets
        the user make room.
        """
        return sum(
            path.stat().st_size
            for path in self.root.iterdir()
            if path.is_file() and path.name.endswith(final_suffix)
        )

    def is_full(self, limit_mb: int) -> bool:
        """Whether the recordings already reach ``limit_mb`` megabytes."""
        return self.used_bytes() >= limit_mb * bytes_per_megabyte

    def archive(self, name: str) -> Path:
        """Move a finished recording into ``archive/``.

        Raises:
            InvalidNameError: If the name is not a recording name.
            FileNotFoundError: If there is no such recording.
            ArchiveExistsError: If ``archive/`` already has that name;
                nothing is overwritten.
        """
        source = self.find(name)
        self.archive_dir.mkdir(exist_ok=True)
        target = self.archive_dir / name
        if target.exists():
            raise ArchiveExistsError(name)
        source.rename(target)
        logger.info("archived %s", name)
        return target

    def recover_incomplete(self) -> list[Path]:
        """Move unfinished recordings into ``incomplete/``.

        Called when the server starts, before any recording can begin,
        so every ``.part.mp4`` file left in the folder is from a writer
        that never closed it.

        Returns:
            The new paths of the moved files.
        """
        moved = []
        for path in sorted(self.root.iterdir()):
            if not (path.is_file() and path.name.endswith(partial_suffix)):
                continue
            self.incomplete_dir.mkdir(exist_ok=True)
            target = self.incomplete_dir / path.name
            if target.exists():
                logger.warning("%s already in incomplete/; left", path.name)
                continue
            path.rename(target)
            logger.warning("moved unfinished %s to incomplete/", path.name)
            moved.append(target)
        return moved

    def _name_taken(self, name: str) -> bool:
        candidates = (
            self.final_path(name),
            self.partial_path(name),
            self.archive_dir / name,
            self.incomplete_dir / self.partial_path(name).name,
        )
        return any(path.exists() for path in candidates)
