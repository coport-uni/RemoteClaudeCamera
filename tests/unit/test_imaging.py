"""Tests for zoom, resize and JPEG encoding on synthetic frames."""

from __future__ import annotations

import numpy as np
import pytest

from wincam import imaging
from wincam.imaging import (
    Frame,
    crop_center,
    encode_jpeg,
    max_zoom,
    min_zoom,
    output_size,
    render,
)

width = 160
height = 120
jpeg_start_marker = b"\xff\xd8"
low_quality = 10
high_quality = 95


def make_coordinate_frame() -> Frame:
    """Frame whose blue channel is the column and green is the row."""
    columns, rows = np.meshgrid(np.arange(width), np.arange(height))
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[..., 0] = columns
    frame[..., 1] = rows
    return frame


def test_zoom_two_keeps_the_centre_half() -> None:
    frame = make_coordinate_frame()
    zoom = 2.0
    cropped = crop_center(frame, zoom)
    top, left = height // 4, width // 4
    expected = frame[top : top + height // 2, left : left + width // 2]
    assert np.array_equal(cropped, expected)


def test_zoom_two_render_at_crop_width_is_the_exact_centre() -> None:
    frame = make_coordinate_frame()
    zoom = 2.0
    image = render(frame, zoom, max_width=width // 2)
    assert np.array_equal(image, crop_center(frame, zoom))


def test_zoom_one_is_the_whole_frame() -> None:
    frame = make_coordinate_frame()
    assert np.array_equal(render(frame, min_zoom, max_width=width), frame)


def test_zoom_keeps_picture_size() -> None:
    frame = make_coordinate_frame()
    image = render(frame, max_zoom, max_width=width)
    assert image.shape == frame.shape


def test_zoom_four_crop_is_a_quarter_of_each_side() -> None:
    frame = make_coordinate_frame()
    cropped = crop_center(frame, max_zoom)
    assert cropped.shape[:2] == (height // 4, width // 4)


@pytest.mark.parametrize("zoom", [min_zoom - 0.5, max_zoom + 0.1])
def test_zoom_out_of_range_is_rejected(zoom: float) -> None:
    with pytest.raises(ValueError):
        crop_center(make_coordinate_frame(), zoom)


def test_max_width_shrinks_and_keeps_aspect_ratio() -> None:
    frame = make_coordinate_frame()
    max_width = width // 4
    image = render(frame, min_zoom, max_width)
    assert image.shape[:2] == (height // 4, width // 4)


def test_max_width_never_enlarges_the_frame() -> None:
    assert output_size(width, height, width * 2) == (width, height)


def test_jpeg_starts_with_the_jpeg_marker() -> None:
    data = encode_jpeg(make_coordinate_frame(), high_quality)
    assert data[: len(jpeg_start_marker)] == jpeg_start_marker


def test_higher_quality_gives_a_larger_file() -> None:
    noise = np.random.default_rng(seed=1).integers(
        0, 256, (height, width, 3), dtype=np.uint8
    )
    assert len(encode_jpeg(noise, high_quality)) > len(
        encode_jpeg(noise, low_quality)
    )


@pytest.mark.parametrize("quality", [0, 101])
def test_quality_out_of_range_is_rejected(quality: int) -> None:
    with pytest.raises(ValueError):
        encode_jpeg(make_coordinate_frame(), quality)


def test_parse_region() -> None:
    region = imaging.parse_region("0.25,0.5,0.5,0.25")
    assert region == imaging.Region(0.25, 0.5, 0.5, 0.25)
    assert region.describe() == "0.25,0.5,0.5,0.25"


@pytest.mark.parametrize(
    "text", ["1,2", "a,b,c,d", "0,0,0,0.5", "-0.1,0,0.5,0.5", "0.6,0,0.5,0.5"]
)
def test_parse_region_rejects(text: str) -> None:
    with pytest.raises(ValueError):
        imaging.parse_region(text)


def test_crop_region_takes_that_part() -> None:
    values = np.arange(100 * 200 * 3, dtype=np.uint32).reshape(100, 200, 3)
    frame: Frame = (values % 256).astype(np.uint8)
    region = imaging.Region(0.25, 0.5, 0.5, 0.25)
    cropped = imaging.crop_region(frame, region)
    assert cropped.shape == (25, 100, 3)
    assert np.array_equal(cropped, frame[50:75, 50:150])


def test_crop_region_refuses_tiny_parts() -> None:
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    with pytest.raises(ValueError):
        imaging.crop_region(frame, imaging.Region(0, 0, 0.05, 0.05))
