"""Tests for the recording folder."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from wincam.storage import (
    ArchiveExistsError,
    InvalidNameError,
    RecordingStore,
    bytes_per_megabyte,
    check_name,
)

start_time = datetime(2026, 12, 16, 18, 39, 5)
first_name = "rec_20261216_183905.mp4"
next_name = "rec_20261216_183906.mp4"
small_file_bytes = 10
limit_mb = 1


def write_bytes(path: Path, size: int) -> Path:
    path.write_bytes(b"\0" * size)
    return path


@pytest.fixture
def store(tmp_path: Path) -> RecordingStore:
    return RecordingStore(tmp_path / "recordings")


def test_names_follow_the_spec_format(store: RecordingStore) -> None:
    assert store.new_name(start_time) == first_name


def test_a_taken_name_moves_to_the_next_second(store: RecordingStore) -> None:
    write_bytes(store.final_path(first_name), small_file_bytes)
    assert store.new_name(start_time) == next_name


def test_an_archived_name_is_not_reused(store: RecordingStore) -> None:
    write_bytes(store.final_path(first_name), small_file_bytes)
    store.archive(first_name)
    assert store.new_name(start_time) == next_name


@pytest.mark.parametrize(
    "name",
    [
        "../.env",
        "..%2F.env",
        "rec_20261216_183905.part.mp4",
        "rec_2026121_183905.mp4",
        "REC_20261216_183905.mp4",
        "rec_20261216_183905.mp4.exe",
        "rec_20261216_183905.avi",
    ],
)
def test_other_names_are_rejected(name: str) -> None:
    with pytest.raises(InvalidNameError):
        check_name(name)


def test_list_shows_finished_files_newest_first(
    store: RecordingStore,
) -> None:
    write_bytes(store.final_path(first_name), small_file_bytes)
    write_bytes(store.final_path(next_name), small_file_bytes)
    write_bytes(store.partial_path("rec_20261216_183907.mp4"), 1)
    names = [file.name for file in store.list_files()]
    assert names == [next_name, first_name]


def test_finish_renames_the_partial_file(store: RecordingStore) -> None:
    write_bytes(store.partial_path(first_name), small_file_bytes)
    store.finish(first_name)
    assert store.final_path(first_name).is_file()
    assert not store.partial_path(first_name).exists()


def test_find_reports_missing_files(store: RecordingStore) -> None:
    with pytest.raises(FileNotFoundError):
        store.find(first_name)


def test_limit_counts_files_in_the_folder(store: RecordingStore) -> None:
    write_bytes(store.final_path(first_name), limit_mb * bytes_per_megabyte)
    assert store.is_full(limit_mb)


def test_archiving_frees_space(store: RecordingStore) -> None:
    write_bytes(store.final_path(first_name), limit_mb * bytes_per_megabyte)
    store.archive(first_name)
    assert not store.is_full(limit_mb)
    assert [file.name for file in store.list_files()] == []
    assert (store.archive_dir / first_name).is_file()


def test_archive_never_overwrites(store: RecordingStore) -> None:
    store.archive_dir.mkdir()
    write_bytes(store.archive_dir / first_name, small_file_bytes)
    write_bytes(store.final_path(first_name), small_file_bytes)
    with pytest.raises(ArchiveExistsError):
        store.archive(first_name)
    assert store.final_path(first_name).is_file()


def test_unfinished_files_move_to_incomplete(store: RecordingStore) -> None:
    partial = write_bytes(store.partial_path(first_name), small_file_bytes)
    write_bytes(store.final_path(next_name), small_file_bytes)
    moved = store.recover_incomplete()
    assert moved == [store.incomplete_dir / partial.name]
    assert not partial.exists()
    assert store.final_path(next_name).is_file()
