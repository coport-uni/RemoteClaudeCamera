"""Pure image operations: digital zoom, size limit and JPEG encoding.

These functions hold no state and never touch the camera, so the unit
tests can check them with synthetic frames.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import numpy.typing as npt

Frame = npt.NDArray[np.uint8]

min_zoom = 1.0
max_zoom = 4.0
min_quality = 1
max_quality = 100
# A region must keep at least this many pixels each way.
min_region_pixels = 16
# Fractions such as 0.7 + 0.3 may add up to a hair over 1.
region_tolerance = 1e-6
region_parts = 4


@dataclass(frozen=True)
class Region:
    """Part of a picture, as fractions of its width and height.

    Fractions keep a region valid for any picture size, so the same
    value works on a contact sheet cell and on the full frame.
    """

    left: float
    top: float
    width: float
    height: float

    def validate(self) -> None:
        """Raise ValueError unless the region lies inside the picture."""
        if not (0 <= self.left < 1 and 0 <= self.top < 1):
            raise ValueError("region left and top must be 0 to below 1")
        if not (0 < self.width <= 1 and 0 < self.height <= 1):
            raise ValueError("region width and height must be above 0 to 1")
        if (
            self.left + self.width > 1 + region_tolerance
            or self.top + self.height > 1 + region_tolerance
        ):
            raise ValueError("region reaches past the edge of the picture")

    def describe(self) -> str:
        """The region as ``left,top,width,height``."""
        return f"{self.left:g},{self.top:g},{self.width:g},{self.height:g}"


def parse_region(text: str) -> Region:
    """Read ``left,top,width,height`` fractions, such as ``0.4,0.5,0.2,0.3``.

    Raises:
        ValueError: If the text is not four numbers or the region does
            not lie inside the picture.
    """
    parts = text.split(",")
    if len(parts) != region_parts:
        raise ValueError(f"region needs left,top,width,height: {text!r}")
    left, top, width, height = (float(part) for part in parts)
    region = Region(left, top, width, height)
    region.validate()
    return region


def crop_region(frame: Frame, region: Region) -> Frame:
    """Cut a region out of a frame.

    Returns:
        A view of the region; no pixels are copied.

    Raises:
        ValueError: If the region is invalid or smaller than 16 pixels
            in either direction on this frame.
    """
    region.validate()
    height, width = frame.shape[:2]
    left = round(region.left * width)
    top = round(region.top * height)
    right = min(width, round((region.left + region.width) * width))
    bottom = min(height, round((region.top + region.height) * height))
    if right - left < min_region_pixels or bottom - top < min_region_pixels:
        raise ValueError(
            f"region is under {min_region_pixels} px on a {width}x{height}"
            " picture"
        )
    return frame[top:bottom, left:right]


def crop_center(frame: Frame, zoom: float) -> Frame:
    """Cut the centre of a frame for a digital zoom.

    Args:
        frame: Image in height x width x channels order.
        zoom: Magnification from 1.0 to 4.0. Width and height of the
            result are those of the frame divided by ``zoom``.

    Returns:
        A view of the centre region; no pixels are copied.

    Raises:
        ValueError: If ``zoom`` is outside 1.0 to 4.0.
    """
    if not min_zoom <= zoom <= max_zoom:
        raise ValueError(f"zoom must be {min_zoom} to {max_zoom}: {zoom}")
    height, width = frame.shape[:2]
    crop_width = max(1, round(width / zoom))
    crop_height = max(1, round(height / zoom))
    left = (width - crop_width) // 2
    top = (height - crop_height) // 2
    return frame[top : top + crop_height, left : left + crop_width]


def output_size(
    frame_width: int, frame_height: int, max_width: int
) -> tuple[int, int]:
    """Return the width and height of a rendered image.

    The image keeps the frame's aspect ratio and is never wider than
    ``max_width`` nor wider than the frame itself.
    """
    width = min(frame_width, max_width)
    height = max(1, round(frame_height * width / frame_width))
    return width, height


def render(frame: Frame, zoom: float, max_width: int) -> Frame:
    """Apply the digital zoom and the width limit to a camera frame.

    The zoomed centre is scaled back to the frame's size, so zoom 2
    shows half the field of view at the same picture size, and then
    limited to ``max_width``.

    Args:
        frame: Camera frame in BGR order.
        zoom: Magnification from 1.0 to 4.0.
        max_width: Largest width of the result in pixels.

    Returns:
        The rendered image.

    Raises:
        ValueError: If ``zoom`` is out of range or ``max_width`` < 1.
    """
    if max_width < 1:
        raise ValueError(f"max_width must be positive: {max_width}")
    height, width = frame.shape[:2]
    cropped = crop_center(frame, zoom)
    target = output_size(width, height, max_width)
    crop_height, crop_width = cropped.shape[:2]
    if (crop_width, crop_height) == target:
        return np.ascontiguousarray(cropped)
    enlarging = target[0] > crop_width
    interpolation = cv2.INTER_CUBIC if enlarging else cv2.INTER_AREA
    resized = cv2.resize(cropped, target, interpolation=interpolation)
    return np.asarray(resized, dtype=np.uint8)


def encode_jpeg(image: Frame, quality: int) -> bytes:
    """Encode an image as JPEG.

    Args:
        image: Image in BGR order.
        quality: JPEG quality from 1 to 100.

    Returns:
        The JPEG file contents.

    Raises:
        ValueError: If ``quality`` is outside 1 to 100.
        RuntimeError: If OpenCV fails to encode the image.
    """
    if not min_quality <= quality <= max_quality:
        raise ValueError(
            f"quality must be {min_quality} to {max_quality}: {quality}"
        )
    ok, encoded = cv2.imencode(
        ".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality]
    )
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return bytes(encoded.tobytes())
