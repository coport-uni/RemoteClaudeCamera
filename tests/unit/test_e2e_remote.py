"""Tests for the mp4 header reader of ``utils/scripts/e2e_remote.py``."""

from __future__ import annotations

import ast
import struct
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from utils.scripts import e2e_remote

clip_fps = 10.0
clip_frames = 25
clip_size = (64, 48)
mvhd_v1_body_size = 108
mvhd_v1_timescale = 1000
mvhd_v1_duration = 7250
script_path = Path(e2e_remote.__file__)


def write_clip(path: Path) -> None:
    """Write a short mp4 the same way the server's recorder does."""
    fourcc = cv2.VideoWriter.fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, clip_fps, clip_size)
    assert writer.isOpened()
    width, height = clip_size
    for index in range(clip_frames):
        frame = np.full((height, width, 3), index, dtype=np.uint8)
        writer.write(frame)
    writer.release()


def box(kind: bytes, body: bytes) -> bytes:
    """Build one mp4 box with a 32-bit size."""
    return struct.pack(">I4s", len(body) + 8, kind) + body


def test_duration_of_opencv_clip(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    write_clip(path)
    expected = clip_frames / clip_fps
    assert e2e_remote.mp4_duration_seconds(path) == pytest.approx(expected)


def test_duration_of_version_1_mvhd(tmp_path: Path) -> None:
    body = bytearray(mvhd_v1_body_size)
    body[0] = 1
    struct.pack_into(
        ">IQ",
        body,
        e2e_remote.mvhd_v1_timing_offset,
        mvhd_v1_timescale,
        mvhd_v1_duration,
    )
    path = tmp_path / "v1.mp4"
    path.write_bytes(
        box(b"ftyp", b"isom\x00\x00\x00\x00")
        + box(b"moov", box(b"mvhd", bytes(body)))
    )
    expected = mvhd_v1_duration / mvhd_v1_timescale
    assert e2e_remote.mp4_duration_seconds(path) == pytest.approx(expected)


def test_missing_mvhd_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "empty.mp4"
    path.write_bytes(box(b"ftyp", b"isom\x00\x00\x00\x00"))
    with pytest.raises(ValueError):
        e2e_remote.mp4_duration_seconds(path)


def test_imports_standard_library_only() -> None:
    tree = ast.parse(script_path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= sys.stdlib_module_names
