"""Take one photo without the HTTP server: ``python -m wincam.snap out.jpg``.

Used for the stage 2 hardware checks. Settings come from ``CAM_``
environment variables and ``.env``, like the server. Exit codes follow
the ``cam.py`` table of spec §8 where they apply: 0 success, 2 usage
error (from argparse), 5 camera unavailable.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from wincam.camera import Camera, CameraUnavailableError
from wincam.config import Settings
from wincam.imaging import (
    encode_jpeg,
    max_quality,
    max_zoom,
    min_quality,
    min_zoom,
    render,
)

exit_success = 0
exit_camera_unavailable = 5
default_max_width = 1280


def parse_arguments(argv: list[str], settings: Settings) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(
        prog="python -m wincam.snap", description="Take one webcam photo."
    )
    parser.add_argument("output", type=Path, help="JPEG file to write")
    parser.add_argument("--zoom", type=float, default=1.0)
    parser.add_argument("--width", type=int, default=default_max_width)
    parser.add_argument("--quality", type=int, default=settings.jpeg_quality)
    arguments = parser.parse_args(argv)
    if not min_zoom <= arguments.zoom <= max_zoom:
        parser.error(f"--zoom must be {min_zoom} to {max_zoom}")
    if arguments.width < 1:
        parser.error("--width must be positive")
    if not min_quality <= arguments.quality <= max_quality:
        parser.error(f"--quality must be {min_quality} to {max_quality}")
    return arguments


def main(argv: list[str]) -> int:
    """Capture, render and save one photo, then print a summary line."""
    settings = Settings()
    arguments = parse_arguments(argv, settings)
    started = time.perf_counter()
    camera = Camera.from_settings(settings)
    try:
        captured = camera.get_frame()
    except CameraUnavailableError as error:
        print(f"CAMERA_UNAVAILABLE: {error}", file=sys.stderr)
        return exit_camera_unavailable
    finally:
        camera.close()
    image = render(captured.image, arguments.zoom, arguments.width)
    data = encode_jpeg(image, arguments.quality)
    output: Path = arguments.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)
    width, height = captured.size
    elapsed = time.perf_counter() - started
    print(
        f"{output} {image.shape[1]}x{image.shape[0]}"
        f" from {width}x{height}, {len(data)} bytes, {elapsed:.3f} s"
    )
    return exit_success


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
