"""Still frames from a finished recording, for viewers that cannot play video.

Claude Code reads images but not video, so the server picks frames from
an mp4 and sends them as JPEGs: either one contact sheet with a time
label in each cell, or separate full-size frames.

Frames are picked in one of two ways:

``uniform``
    Evenly spaced over the time range, first and last frame included.
``change``
    The first frame of the range, then the moments where the picture
    changes most from the analysed frame before it. Each frame carries
    its change score, the mean absolute difference of small grey
    thumbnails on a 0-255 scale; a still scene stays near the noise
    level of about 1, so a low score means "nothing happened".

The recorder writes frames by elapsed time (spec §4), so a frame's time
is its index divided by the file's frame rate.
"""

from __future__ import annotations

import io
import json
import math
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from wincam.imaging import (
    Frame,
    Region,
    crop_center,
    crop_region,
    encode_jpeg,
    max_zoom,
    min_zoom,
    output_size,
)

FrameMode = Literal["uniform", "change"]

min_frame_count = 1
max_frame_count = 24
default_frame_count = 8
min_sheet_width = 640
max_sheet_width = 3072
# Claude scales images down beyond about 1568 px on the long side.
default_sheet_width = 1536
max_sheet_columns = 4
# Change scores are computed on thumbnails this wide, and on at most
# this many frames of the range, so a 10 min file stays fast.
thumbnail_width = 160
max_analysed_frames = 600
header_height = 32
label_scale = 0.5
header_scale = 0.6
label_thickness = 1
label_padding = 4
white = (255, 255, 255)
black = (0, 0, 0)
sheet_background = (40, 40, 40)
sheet_quality = 85
frame_quality = 90


class UnreadableVideoError(Exception):
    """The file cannot be decoded as video."""


class InvalidRangeError(ValueError):
    """The requested time range holds no frame of the file."""


@dataclass(frozen=True)
class VideoInfo:
    """Frame count, rate and size of a video file."""

    frame_count: int
    fps: float
    width: int
    height: int

    @property
    def duration(self) -> float:
        """Length in seconds."""
        return self.frame_count / self.fps


@dataclass(frozen=True)
class View:
    """The part of each frame to keep: a centre zoom or a region.

    Raises:
        ValueError: If the zoom is out of range, the region is invalid,
            or both are given.
    """

    zoom: float = min_zoom
    region: Region | None = None

    def __post_init__(self) -> None:
        if not min_zoom <= self.zoom <= max_zoom:
            raise ValueError(f"zoom must be {min_zoom} to {max_zoom}")
        if self.region is not None:
            if self.zoom != min_zoom:
                raise ValueError("give zoom or region, not both")
            self.region.validate()

    def apply(self, frame: Frame) -> Frame:
        """Crop one frame."""
        if self.region is not None:
            return np.ascontiguousarray(crop_region(frame, self.region))
        if self.zoom != min_zoom:
            return np.ascontiguousarray(crop_center(frame, self.zoom))
        return frame

    def describe(self) -> str:
        """Short text for a sheet title; empty for the whole frame."""
        if self.region is not None:
            return f"region {self.region.describe()}"
        if self.zoom != min_zoom:
            return f"zoom {self.zoom:g}"
        return ""


whole_frame = View()


@dataclass(frozen=True)
class PickedFrame:
    """One frame chosen from a recording."""

    index: int
    seconds: float
    image: Frame
    # None in uniform mode; the first frame of a change pick scores 0.
    change: float | None


def open_video(path: Path) -> cv2.VideoCapture:
    """Open a video file for reading.

    Raises:
        UnreadableVideoError: If OpenCV cannot open it.
    """
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        capture.release()
        raise UnreadableVideoError(f"cannot open {path.name} as video")
    return capture


def read_info(path: Path) -> VideoInfo:
    """Return frame count, rate and size of a video file.

    Raises:
        UnreadableVideoError: If the file has no frames or no frame rate.
    """
    capture = open_video(path)
    try:
        info = VideoInfo(
            frame_count=int(capture.get(cv2.CAP_PROP_FRAME_COUNT)),
            fps=float(capture.get(cv2.CAP_PROP_FPS)),
            width=int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
            height=int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        )
    finally:
        capture.release()
    if info.frame_count < 1 or info.fps <= 0:
        raise UnreadableVideoError(f"{path.name} has no readable frames")
    return info


def frame_range(
    info: VideoInfo, start: float | None, end: float | None
) -> tuple[int, int]:
    """Turn a time range in seconds into first and last frame indices.

    Args:
        info: The file's frame count and rate.
        start: First second to include; None means the beginning.
        end: Last second to include; None means the end.

    Raises:
        InvalidRangeError: If the range is empty or outside the file.
    """
    first = 0 if start is None else math.ceil(start * info.fps)
    last = info.frame_count - 1
    if end is not None:
        last = min(last, math.floor(end * info.fps))
    if start is not None and end is not None and end <= start:
        raise InvalidRangeError(f"end {end} s is not after start {start} s")
    if first > last:
        raise InvalidRangeError(
            f"no frame between {start} s and {end} s in a"
            f" {info.duration:.3f} s recording"
        )
    return first, last


def uniform_indices(first: int, last: int, count: int) -> list[int]:
    """Spread ``count`` frame indices evenly over first..last, both ends in."""
    if count == 1:
        return [first]
    span = last - first
    picked = {first + round(span * step / (count - 1)) for step in range(count)}
    return sorted(picked)


def thumbnail(image: Frame) -> np.ndarray:
    """Small grey copy used to measure how much the picture changes."""
    height, width = image.shape[:2]
    size = output_size(width, height, thumbnail_width)
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(grey, size, interpolation=cv2.INTER_AREA)
    return np.asarray(small, dtype=np.float32)


def iterate_frames(
    path: Path,
    first: int,
    last: int,
    wanted: Callable[[int], bool],
    view: View = whole_frame,
) -> Iterator[tuple[int, Frame]]:
    """Yield (index, image) for the frames ``wanted`` accepts.

    Each image is cropped to ``view``.

    The file is read in order from the start: seeking in mp4 lands on
    key frames, so exact indices need a sequential read. Frames that
    are not wanted are only grabbed, not converted.
    """
    capture = open_video(path)
    try:
        for index in range(last + 1):
            if not capture.grab():
                return
            if index < first or not wanted(index):
                continue
            ok, image = capture.retrieve()
            if not ok:
                return
            yield index, view.apply(np.asarray(image, dtype=np.uint8))
    finally:
        capture.release()


def change_scores(
    path: Path, first: int, last: int, view: View = whole_frame
) -> dict[int, float]:
    """Mean absolute thumbnail difference to the previous analysed frame.

    The first frame of the range gets 0.
    """
    step = max(1, math.ceil((last - first + 1) / max_analysed_frames))
    scores: dict[int, float] = {}
    previous: np.ndarray | None = None
    for index, image in iterate_frames(
        path,
        first,
        last,
        lambda index: (index - first) % step == 0,
        view,
    ):
        current = thumbnail(image)
        if previous is None:
            scores[index] = 0.0
        else:
            scores[index] = float(np.mean(np.abs(current - previous)))
        previous = current
    return scores


def change_indices(
    scores: dict[int, float], first: int, last: int, count: int
) -> list[int]:
    """First frame, then the highest scores kept apart from each other.

    Peaks closer than a fraction of the range to an accepted peak are
    skipped, so one movement does not fill every slot. The first frame
    is only the baseline and does not push peaks away: a change right
    after the start of the range must still be found.
    """
    min_gap = (last - first + 1) / (2 * count)
    peaks: list[int] = []
    ranked = sorted(scores, key=lambda index: scores[index], reverse=True)
    for index in ranked:
        if len(peaks) == count - 1:
            break
        if index == first:
            continue
        if all(abs(index - other) >= min_gap for other in peaks):
            peaks.append(index)
    return sorted([first, *peaks])


def pick_frames(
    path: Path,
    count: int,
    mode: FrameMode = "uniform",
    start: float | None = None,
    end: float | None = None,
    view: View = whole_frame,
) -> tuple[VideoInfo, list[PickedFrame]]:
    """Choose ``count`` frames of a recording.

    Args:
        path: The mp4 file.
        count: Number of frames, 1 to 24; fewer come back when the
            range holds fewer frames.
        mode: ``uniform`` or ``change``, see the module docstring.
        start: First second to consider; None means the beginning.
        end: Last second to consider; None means the end.
        view: Centre zoom or region to keep. Change scores are measured
            on the crop too, so a small screen in the picture counts
            fully.

    Returns:
        The file's info and the frames in time order.

    Raises:
        ValueError: If ``count`` is out of range or the region is
            under 16 pixels on this file.
        InvalidRangeError: If the time range holds no frame.
        UnreadableVideoError: If the file cannot be decoded.
    """
    if not min_frame_count <= count <= max_frame_count:
        raise ValueError(
            f"count must be {min_frame_count} to {max_frame_count}: {count}"
        )
    info = read_info(path)
    first, last = frame_range(info, start, end)
    scores: dict[int, float] | None = None
    if mode == "change":
        scores = change_scores(path, first, last, view)
        indices = change_indices(scores, first, last, count)
    else:
        indices = uniform_indices(first, last, count)
    wanted = set(indices)
    picked = [
        PickedFrame(
            index=index,
            seconds=index / info.fps,
            image=image,
            change=None if scores is None else scores.get(index),
        )
        for index, image in iterate_frames(
            path, first, last, lambda index: index in wanted, view
        )
    ]
    if not picked:
        raise UnreadableVideoError(f"{path.name}: no frame could be decoded")
    return info, picked


def frame_label(frame: PickedFrame) -> str:
    """Time, and change score when there is one, for a sheet cell."""
    label = f"t={frame.seconds:.2f}s"
    if frame.change is not None:
        label += f" change={frame.change:.1f}"
    return label


def draw_label(image: Frame, text: str, scale: float) -> None:
    """Write white text on a black box in the top left corner."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    (width, height), baseline = cv2.getTextSize(
        text, font, scale, label_thickness
    )
    box_right = width + 2 * label_padding
    box_bottom = height + baseline + 2 * label_padding
    cv2.rectangle(image, (0, 0), (box_right, box_bottom), black, cv2.FILLED)
    origin = (label_padding, label_padding + height)
    cv2.putText(
        image, text, origin, font, scale, white, label_thickness, cv2.LINE_AA
    )


def contact_sheet(
    frames: list[PickedFrame], title: str, sheet_width: int
) -> Frame:
    """Lay frames out in a grid of up to four columns, oldest first.

    Args:
        frames: Frames in time order, all of one size.
        title: Line written in a strip above the grid.
        sheet_width: Width of the whole sheet in pixels.
    """
    columns = min(len(frames), max_sheet_columns)
    rows = math.ceil(len(frames) / columns)
    frame_height, frame_width = frames[0].image.shape[:2]
    cell_width = sheet_width // columns
    # Scale every frame to the cell width, up as well as down, so small
    # recordings still fill the sheet.
    cell_height = max(1, round(frame_height * cell_width / frame_width))
    cell_size = (cell_width, cell_height)
    sheet = np.full(
        (header_height + rows * cell_height, columns * cell_width, 3),
        sheet_background,
        dtype=np.uint8,
    )
    for position, frame in enumerate(frames):
        resized = cv2.resize(
            frame.image, cell_size, interpolation=cv2.INTER_AREA
        )
        cell: Frame = np.ascontiguousarray(resized, dtype=np.uint8)
        draw_label(cell, frame_label(frame), label_scale)
        row, column = divmod(position, columns)
        top = header_height + row * cell_height
        left = column * cell_width
        sheet[top : top + cell_height, left : left + cell_size[0]] = cell
    draw_label(sheet, title, header_scale)
    return sheet


def sheet_title(
    name: str,
    info: VideoInfo,
    frames: list[PickedFrame],
    mode: FrameMode,
    view: View,
) -> str:
    """Header line of a contact sheet."""
    span = f"{frames[0].seconds:.2f}-{frames[-1].seconds:.2f} s"
    title = (
        f"{name}  {mode}  {len(frames)} frames  {span}"
        f"  of {info.duration:.2f} s"
    )
    if view.describe():
        title += f"  {view.describe()}"
    return title


def render_sheet(
    path: Path,
    count: int,
    mode: FrameMode,
    start: float | None,
    end: float | None,
    sheet_width: int,
    view: View = whole_frame,
) -> bytes:
    """Pick frames and return the contact sheet as JPEG bytes."""
    info, frames = pick_frames(path, count, mode, start, end, view)
    title = sheet_title(path.name, info, frames, mode, view)
    sheet = contact_sheet(frames, title, sheet_width)
    return encode_jpeg(sheet, sheet_quality)


def frame_file_name(position: int, frame: PickedFrame) -> str:
    """Name of one frame inside the zip, sortable by time."""
    return f"frame_{position + 1:02d}_t{frame.seconds:07.3f}s.jpg"


def render_frames_zip(
    path: Path,
    count: int,
    mode: FrameMode,
    start: float | None,
    end: float | None,
    max_width: int,
    view: View = whole_frame,
) -> bytes:
    """Pick frames and return a zip of JPEGs plus ``index.json``.

    ``index.json`` lists, per frame, the file name, frame index, time in
    seconds and change score, so the reader does not have to parse file
    names.
    """
    info, frames = pick_frames(path, count, mode, start, end, view)
    entries = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for position, frame in enumerate(frames):
            height, width = frame.image.shape[:2]
            size = output_size(width, height, max_width)
            image = frame.image
            if size != (width, height):
                resized = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
                image = np.asarray(resized, dtype=np.uint8)
            file_name = frame_file_name(position, frame)
            archive.writestr(file_name, encode_jpeg(image, frame_quality))
            entries.append(
                {
                    "file": file_name,
                    "index": frame.index,
                    "seconds": round(frame.seconds, 3),
                    "change": None
                    if frame.change is None
                    else round(frame.change, 2),
                }
            )
        index = {
            "recording": path.name,
            "mode": mode,
            "zoom": view.zoom,
            "region": None if view.region is None else view.region.describe(),
            "duration": round(info.duration, 3),
            "fps": info.fps,
            "frames": entries,
        }
        archive.writestr("index.json", json.dumps(index, indent=2))
    return buffer.getvalue()
