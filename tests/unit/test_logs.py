"""The size-rotated log file that moves old files to ``archive/``."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from wincam import logs
from wincam.logs import ArchivingFileHandler

fixed_stamp = "20261217_120000"
small_limit_bytes = 200
line = "x" * 60


def fixed() -> str:
    return fixed_stamp


@pytest.fixture
def restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    for handler in root.handlers:
        handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)


def write_lines(handler: ArchivingFileHandler, count: int) -> None:
    logger = logging.getLogger("test_logs")
    logger.propagate = False
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        for _ in range(count):
            logger.info(line)
    finally:
        logger.removeHandler(handler)


def test_full_files_move_to_the_archive(tmp_path: Path) -> None:
    path = tmp_path / "logs" / logs.log_file_name
    handler = ArchivingFileHandler(path, small_limit_bytes, stamp=fixed)
    try:
        write_lines(handler, 20)
    finally:
        handler.close()
    archived = sorted((tmp_path / "logs" / "archive").iterdir())
    names = [file.name for file in archived]
    assert names[0] == f"wincam_{fixed_stamp}.log"
    assert names[1] == f"wincam_{fixed_stamp}_1.log"
    assert all(file.stat().st_size <= small_limit_bytes for file in archived)
    # Nothing was deleted: every line is in the live file or an archive.
    text = path.read_text(encoding="utf-8") + "".join(
        file.read_text(encoding="utf-8") for file in archived
    )
    assert text.count(line) == 20


def test_live_file_is_appended_across_restarts(tmp_path: Path) -> None:
    path = tmp_path / logs.log_file_name
    for _ in range(2):
        handler = ArchivingFileHandler(path, 10 * small_limit_bytes)
        try:
            write_lines(handler, 1)
        finally:
            handler.close()
    assert path.read_text(encoding="utf-8").count(line) == 2


@pytest.mark.usefixtures("restore_root_logger")
def test_without_a_console_everything_goes_to_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # pythonw.exe sets sys.stderr to None.
    monkeypatch.setattr("sys.stderr", None)
    handler = logs.configure_logging("INFO", tmp_path, 1)
    # uvicorn's own loggers are checked on the real server: tests that
    # start uvicorn with its default config stop them from propagating.
    logging.getLogger("wincam.app").info("started")
    handler.flush()
    root = logging.getLogger()
    assert root.handlers == [handler]
    content = Path(handler.baseFilename).read_text(encoding="utf-8")
    assert "wincam.app: started" in content


@pytest.mark.usefixtures("restore_root_logger")
def test_with_a_console_both_get_records(tmp_path: Path) -> None:
    handler = logs.configure_logging("INFO", tmp_path, 1)
    kinds = {type(item) for item in logging.getLogger().handlers}
    assert kinds == {ArchivingFileHandler, logging.StreamHandler}
    assert handler in logging.getLogger().handlers
