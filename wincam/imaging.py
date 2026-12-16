"""Pure image operations: digital zoom, size limit and JPEG encoding.

These functions hold no state and never touch the camera, so the unit
tests can check them with synthetic frames.
"""

from __future__ import annotations

import cv2
import numpy as np
import numpy.typing as npt

Frame = npt.NDArray[np.uint8]

min_zoom = 1.0
max_zoom = 4.0
min_quality = 1
max_quality = 100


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
