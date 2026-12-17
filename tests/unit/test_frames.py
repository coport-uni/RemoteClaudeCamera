"""Frame picking and contact sheets on synthetic mp4 files."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from tests.videos import (
    background_level,
    event_frame_count,
    event_frames,
    plain_frame,
    ramp_frames,
    square_appears,
    square_disappears,
    square_level,
    square_size,
    video_fps,
    video_height,
    video_width,
    write_video,
)
from wincam import frames
from wincam.frames import InvalidRangeError, UnreadableVideoError, View
from wincam.imaging import Region, max_zoom

ramp_count = 25
ramp_step = 10
# mp4v is lossy: decoded grey levels come out about 3 low. Half a step
# still tells neighbouring frames apart.
level_tolerance = ramp_step / 2
# A still scene scores near 0 on synthetic frames; the square changes a
# quarter of the picture by about 215 levels.
event_score_floor = 20.0
still_score_ceiling = 2.0


@pytest.fixture
def ramp_video(tmp_path: Path) -> Path:
    path = tmp_path / "ramp.mp4"
    write_video(path, ramp_frames(ramp_count, ramp_step))
    return path


@pytest.fixture
def event_video(tmp_path: Path) -> Path:
    path = tmp_path / "event.mp4"
    write_video(path, event_frames())
    return path


def test_read_info(ramp_video: Path) -> None:
    info = frames.read_info(ramp_video)
    assert info.frame_count == ramp_count
    assert info.fps == pytest.approx(video_fps)
    assert (info.width, info.height) == (video_width, video_height)
    assert info.duration == pytest.approx(ramp_count / video_fps)


def test_unreadable_file(tmp_path: Path) -> None:
    path = tmp_path / "broken.mp4"
    path.write_bytes(b"not a video")
    with pytest.raises(UnreadableVideoError):
        frames.read_info(path)


def test_uniform_indices_include_both_ends() -> None:
    assert frames.uniform_indices(0, 10, 3) == [0, 5, 10]
    assert frames.uniform_indices(4, 4, 3) == [4]
    assert frames.uniform_indices(7, 20, 1) == [7]


def test_frame_range(ramp_video: Path) -> None:
    info = frames.read_info(ramp_video)
    last = ramp_count - 1
    assert frames.frame_range(info, None, None) == (0, last)
    assert frames.frame_range(info, 1.0, 2.0) == (10, 20)
    assert frames.frame_range(info, 0.0, 100.0) == (0, last)
    with pytest.raises(InvalidRangeError):
        frames.frame_range(info, 2.0, 1.0)
    with pytest.raises(InvalidRangeError):
        frames.frame_range(info, 100.0, None)


def test_uniform_pick_returns_the_right_frames(ramp_video: Path) -> None:
    count = 5
    _, picked = frames.pick_frames(ramp_video, count)
    expected = frames.uniform_indices(0, ramp_count - 1, count)
    assert [frame.index for frame in picked] == expected
    for frame in picked:
        assert frame.seconds == pytest.approx(frame.index / video_fps)
        assert frame.change is None
        level = float(np.mean(frame.image))
        assert level == pytest.approx(
            frame.index * ramp_step, abs=level_tolerance
        )


def test_time_range_limits_the_pick(ramp_video: Path) -> None:
    _, picked = frames.pick_frames(ramp_video, 3, start=1.0, end=2.0)
    assert [frame.index for frame in picked] == [10, 15, 20]


def test_change_pick_finds_the_event(event_video: Path) -> None:
    _, picked = frames.pick_frames(event_video, 3, mode="change")
    indices = [frame.index for frame in picked]
    assert indices == [0, square_appears, square_disappears]
    changes = [frame.change for frame in picked]
    assert changes[0] == 0.0
    assert all(
        change is not None and change > event_score_floor
        for change in changes[1:]
    )


def test_change_scores_stay_low_on_a_still_scene(event_video: Path) -> None:
    scores = frames.change_scores(event_video, 0, square_appears - 1)
    assert len(scores) == square_appears
    assert max(scores.values()) < still_score_ceiling


def test_count_out_of_range(ramp_video: Path) -> None:
    with pytest.raises(ValueError):
        frames.pick_frames(ramp_video, frames.max_frame_count + 1)
    with pytest.raises(ValueError):
        frames.pick_frames(ramp_video, frames.min_frame_count - 1)


def test_contact_sheet_layout(event_video: Path) -> None:
    count = 6
    sheet_width = 800
    _, picked = frames.pick_frames(event_video, count)
    sheet = frames.contact_sheet(picked, "title", sheet_width)
    columns = frames.max_sheet_columns
    rows = 2
    cell_width = sheet_width // columns
    cell_height = round(video_height * cell_width / video_width)
    expected_height = frames.header_height + rows * cell_height
    assert sheet.shape == (expected_height, columns * cell_width, 3)


def test_render_sheet_is_a_jpeg(event_video: Path) -> None:
    content = frames.render_sheet(
        event_video, 4, "uniform", None, None, frames.min_sheet_width
    )
    decoded = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert decoded.shape[1] == frames.min_sheet_width


def test_frames_zip_has_frames_and_index(event_video: Path) -> None:
    count = 3
    content = frames.render_frames_zip(
        event_video, count, "change", None, None, video_width
    )
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = archive.namelist()
        index = json.loads(archive.read("index.json"))
        jpegs = [name for name in names if name.endswith(".jpg")]
        assert len(jpegs) == count
        for name in jpegs:
            data = np.frombuffer(archive.read(name), np.uint8)
            assert cv2.imdecode(data, cv2.IMREAD_COLOR) is not None
    assert index["mode"] == "change"
    assert index["duration"] == pytest.approx(event_frame_count / video_fps)
    listed = [entry["file"] for entry in index["frames"]]
    assert listed == sorted(jpegs)
    seconds = [entry["seconds"] for entry in index["frames"]]
    assert seconds == [
        0.0,
        square_appears / video_fps,
        square_disappears / video_fps,
    ]


corner_block = 8
corner_change_frame = 5
corner_frame_count = 10
zoom_factor = 2.0
# A quarter of the width and a third of the height: 16x16 px at the top
# left of a 64x48 video, around the 8x8 corner block.
corner_region = Region(0.0, 0.0, 0.25, 1 / 3)


def corner_event_video(path: Path) -> None:
    """A change in the top left corner only, outside a 2x centre crop."""
    clip = []
    for index in range(corner_frame_count):
        frame = plain_frame(background_level)
        if index >= corner_change_frame:
            frame[:corner_block, :corner_block] = square_level
        clip.append(frame)
    write_video(path, clip)


def test_zoom_crops_the_centre(event_video: Path) -> None:
    _, picked = frames.pick_frames(event_video, 2, view=View(zoom=zoom_factor))
    height, width = picked[0].image.shape[:2]
    assert (width, height) == (
        round(video_width / zoom_factor),
        round(video_height / zoom_factor),
    )


def test_change_scores_follow_the_zoom(tmp_path: Path) -> None:
    path = tmp_path / "corner.mp4"
    corner_event_video(path)
    last = corner_frame_count - 1
    full = frames.change_scores(path, 0, last)
    zoomed = frames.change_scores(path, 0, last, View(zoom=zoom_factor))
    corner = frames.change_scores(path, 0, last, View(region=corner_region))
    assert full[corner_change_frame] > still_score_ceiling
    assert max(zoomed.values()) < still_score_ceiling
    # The region sees the corner block fill a quarter of its picture.
    assert corner[corner_change_frame] > full[corner_change_frame]


def test_region_crops_that_part(event_video: Path) -> None:
    _, picked = frames.pick_frames(
        event_video, 1, view=View(region=corner_region)
    )
    height, width = picked[0].image.shape[:2]
    assert (width, height) == (
        round(video_width * corner_region.width),
        round(video_height * corner_region.height),
    )


@pytest.mark.parametrize(
    "arguments",
    [
        {"zoom": max_zoom + 1},
        {"zoom": zoom_factor, "region": corner_region},
        {"region": Region(0.9, 0.0, 0.5, 0.5)},
    ],
)
def test_bad_views(arguments: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        View(**arguments)


def test_region_too_small_for_the_file(event_video: Path) -> None:
    tiny = View(region=Region(0.0, 0.0, 0.1, 0.1))
    with pytest.raises(ValueError):
        frames.pick_frames(event_video, 1, view=tiny)


early_change_frame = 3
early_frame_count = 60


def test_change_right_after_the_start_is_kept(tmp_path: Path) -> None:
    # The first frame is only the baseline: a change soon after it must
    # not be dropped for being too close to it.
    clip = []
    for index in range(early_frame_count):
        frame = plain_frame(background_level)
        if index >= early_change_frame:
            frame[:square_size, :square_size] = square_level
        clip.append(frame)
    path = tmp_path / "early.mp4"
    write_video(path, clip)
    _, picked = frames.pick_frames(path, 3, mode="change")
    assert [frame.index for frame in picked][:2] == [0, early_change_frame]
