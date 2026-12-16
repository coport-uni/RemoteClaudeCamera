"""HTTP API of the wincam server (spec §4).

``create_app`` receives the camera and the settings, so tests can pass a
camera built on a fake device. Injecting both, the fail-closed token
check and the ``Cache-Control: no-store`` header follow the reference
project bkosciow/mcp_camera (MIT, commit e1ffd98).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse, Response

from wincam import __version__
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
from wincam.security import is_authorized, validate_auth_token

logger = logging.getLogger(__name__)
access_logger = logging.getLogger("wincam.access")

min_capture_width = 160
max_capture_width = 3840
default_capture_width = 1280
no_store_headers = {"Cache-Control": "no-store"}


class ApiError(Exception):
    """An error answered with the spec §4 JSON body.

    Args:
        status_code: HTTP status of the response.
        code: Machine-readable error code such as ``UNAUTHORIZED``.
        message: Human-readable description.
    """

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def error_response(error: ApiError) -> JSONResponse:
    """Build the ``{"error": ..., "code": ...}`` response."""
    headers = dict(no_store_headers)
    if error.status_code == HTTPStatus.UNAUTHORIZED:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(
        status_code=error.status_code,
        content={"error": error.message, "code": error.code},
        headers=headers,
    )


def format_timestamp(seconds: float) -> str:
    """Format epoch seconds as local ISO 8601 with milliseconds."""
    moment = datetime.fromtimestamp(seconds).astimezone()
    return moment.isoformat(timespec="milliseconds")


def client_address(request: Request) -> str:
    """Return the caller's IP address for the access log."""
    return request.client.host if request.client else "unknown"


def create_app(camera: Camera, settings: Settings) -> FastAPI:
    """Build the API around a camera.

    Args:
        camera: The shared camera; the app closes it on shutdown.
        settings: Server settings; ``auth_token`` must be valid.

    Returns:
        The FastAPI application.

    Raises:
        InvalidTokenError: If ``settings.auth_token`` is missing or weak,
            so the server never runs without authentication.
    """
    token = validate_auth_token(settings.auth_token)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        camera.close()

    app = FastAPI(title="wincam", version=__version__, lifespan=lifespan)

    @app.exception_handler(ApiError)
    async def handle_api_error(_: Request, error: ApiError) -> JSONResponse:
        return error_response(error)

    def require_token(
        authorization: Annotated[str | None, Header()] = None,
    ) -> None:
        if not is_authorized(authorization, token):
            raise ApiError(
                HTTPStatus.UNAUTHORIZED,
                "UNAUTHORIZED",
                "missing or wrong token",
            )

    authorized = [Depends(require_token)]

    @app.get("/health")
    def health() -> dict[str, Any]:
        """Service status; no token needed, so no device details."""
        return {
            "status": "ok",
            "version": __version__,
            "name": settings.name,
            "recording": False,
        }

    @app.get("/camera", dependencies=authorized)
    def camera_info() -> JSONResponse:
        """Camera settings, the newest frame size and accepted sizes."""
        try:
            sizes = camera.supported_sizes()
        except CameraUnavailableError as error:
            raise ApiError(
                HTTPStatus.SERVICE_UNAVAILABLE, "CAMERA_UNAVAILABLE", str(error)
            ) from error
        frame_size = camera.last_frame_size
        content = {
            "name": settings.name,
            "index": settings.index,
            "backend": settings.backend,
            "open": camera.is_open,
            "requested_size": {
                "width": settings.width,
                "height": settings.height,
            },
            "frame_size": (
                None
                if frame_size is None
                else {"width": frame_size[0], "height": frame_size[1]}
            ),
            "supported_sizes": [
                {"width": width, "height": height} for width, height in sizes
            ],
        }
        return JSONResponse(content=content, headers=no_store_headers)

    @app.get("/capture", dependencies=authorized)
    def capture(
        request: Request,
        max_width: Annotated[
            int, Query(ge=min_capture_width, le=max_capture_width)
        ] = default_capture_width,
        zoom: Annotated[float, Query(ge=min_zoom, le=max_zoom)] = min_zoom,
        quality: Annotated[
            int | None, Query(ge=min_quality, le=max_quality)
        ] = None,
    ) -> Response:
        """One fresh JPEG photo."""
        jpeg_quality = settings.jpeg_quality if quality is None else quality
        access_logger.info(
            "capture from %s max_width=%d zoom=%.2f quality=%d",
            client_address(request),
            max_width,
            zoom,
            jpeg_quality,
        )
        try:
            captured = camera.get_frame()
        except CameraUnavailableError as error:
            raise ApiError(
                HTTPStatus.SERVICE_UNAVAILABLE, "CAMERA_UNAVAILABLE", str(error)
            ) from error
        image = render(captured.image, zoom, max_width)
        width, height = captured.size
        headers = {
            **no_store_headers,
            "X-Captured-At": format_timestamp(captured.captured_at),
            "X-Frame-Size": f"{width}x{height}",
        }
        return Response(
            content=encode_jpeg(image, jpeg_quality),
            media_type="image/jpeg",
            headers=headers,
        )

    return app
