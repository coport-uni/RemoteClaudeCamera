"""HTTP API of the wincam server (spec §4).

``create_app`` receives the camera and the settings, so tests can pass a
camera built on a fake device. Injecting both, the fail-closed token
check and the ``Cache-Control: no-store`` header follow the reference
project bkosciow/mcp_camera (MIT, commit e1ffd98).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, Header, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from wincam import __version__
from wincam.camera import Camera, CameraUnavailableError
from wincam.config import Settings
from wincam.frames import (
    FrameMode,
    UnreadableVideoError,
    View,
    default_frame_count,
    default_sheet_width,
    max_frame_count,
    max_sheet_width,
    min_frame_count,
    min_sheet_width,
    render_frames_zip,
    render_sheet,
)
from wincam.imaging import (
    encode_jpeg,
    max_quality,
    max_zoom,
    min_quality,
    min_zoom,
    parse_region,
    render,
)
from wincam.recorder import (
    AlreadyRecordingError,
    NotRecordingError,
    Recorder,
    StorageFullError,
    max_fps,
    max_width_limit,
    min_fps,
    min_seconds,
    min_width,
)
from wincam.security import is_authorized, validate_auth_token
from wincam.storage import (
    ArchiveExistsError,
    InvalidNameError,
    RecordingFile,
    RecordingStore,
    check_name,
)

logger = logging.getLogger(__name__)
access_logger = logging.getLogger("wincam.access")

min_capture_width = 160
max_capture_width = 3840
default_capture_width = 1280
no_store_headers = {"Cache-Control": "no-store"}
default_record_seconds = 30
default_record_fps = 15
default_record_width = 1280
spec_record_max_seconds = 600

FrameCount = Annotated[int, Query(ge=min_frame_count, le=max_frame_count)]
Seconds = Annotated[float | None, Query(ge=0)]
RegionText = Annotated[
    str | None, Query(description="left,top,width,height as fractions")
]


class RecordStartRequest(BaseModel):
    """Body of ``POST /record/start``; every field is optional."""

    # None means the default: 30 s, or CAM_RECORD_MAX_SECONDS if lower.
    max_seconds: int | None = Field(
        default=None, ge=min_seconds, le=spec_record_max_seconds
    )
    fps: int = Field(default=default_record_fps, ge=min_fps, le=max_fps)
    max_width: int = Field(
        default=default_record_width, ge=min_width, le=max_width_limit
    )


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


def describe_file(file: RecordingFile) -> dict[str, Any]:
    """JSON form of one recording in the list."""
    return {
        "name": file.name,
        "bytes": file.bytes,
        "created_at": format_timestamp(file.created_at),
        "seconds": None if file.seconds is None else round(file.seconds, 3),
    }


def build_recorder(camera: Camera, settings: Settings) -> Recorder:
    """Open the recording folder and move unfinished files aside."""
    store = RecordingStore(settings.record_dir)
    moved = store.recover_incomplete()
    if moved:
        logger.warning("moved %d unfinished recording(s)", len(moved))
    return Recorder(camera, store, settings.storage_limit_mb)


def create_app(
    camera: Camera, settings: Settings, recorder: Recorder | None = None
) -> FastAPI:
    """Build the API around a camera.

    Args:
        camera: The shared camera; the app closes it on shutdown.
        settings: Server settings; ``auth_token`` must be valid.
        recorder: Recorder to use; by default one is built on
            ``settings.record_dir``, after moving unfinished recordings
            into ``incomplete/``.

    Returns:
        The FastAPI application.

    Raises:
        InvalidTokenError: If ``settings.auth_token`` is missing or weak,
            so the server never runs without authentication.
    """
    token = validate_auth_token(settings.auth_token)
    if recorder is None:
        recorder = build_recorder(camera, settings)
    active_recorder = recorder
    store = recorder.store

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        active_recorder.close()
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
            "recording": active_recorder.is_recording(),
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

    @app.post(
        "/record/start",
        dependencies=authorized,
        status_code=HTTPStatus.CREATED,
    )
    def record_start(
        request: Request,
        body: Annotated[RecordStartRequest | None, Body()] = None,
    ) -> dict[str, Any]:
        """Start a server-side recording."""
        options = body or RecordStartRequest()
        max_seconds = (
            min(default_record_seconds, settings.record_max_seconds)
            if options.max_seconds is None
            else options.max_seconds
        )
        access_logger.info(
            "record start from %s max_seconds=%d fps=%d max_width=%d",
            client_address(request),
            max_seconds,
            options.fps,
            options.max_width,
        )
        if max_seconds > settings.record_max_seconds:
            raise ApiError(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                "INVALID_ARGUMENT",
                "max_seconds is above CAM_RECORD_MAX_SECONDS"
                f" ({settings.record_max_seconds})",
            )
        try:
            started = active_recorder.start(
                max_seconds, options.fps, options.max_width
            )
        except AlreadyRecordingError as error:
            raise ApiError(
                HTTPStatus.CONFLICT, "ALREADY_RECORDING", str(error)
            ) from error
        except StorageFullError as error:
            raise ApiError(
                HTTPStatus.INSUFFICIENT_STORAGE, "STORAGE_FULL", str(error)
            ) from error
        except CameraUnavailableError as error:
            raise ApiError(
                HTTPStatus.SERVICE_UNAVAILABLE, "CAMERA_UNAVAILABLE", str(error)
            ) from error
        return {
            "name": started.name,
            "started_at": format_timestamp(started.started_at),
            "max_seconds": started.max_seconds,
            "fps": started.fps,
        }

    @app.post("/record/stop", dependencies=authorized)
    def record_stop(request: Request) -> dict[str, Any]:
        """Stop the running recording and close its file."""
        access_logger.info("record stop from %s", client_address(request))
        try:
            result = active_recorder.stop()
        except NotRecordingError as error:
            raise ApiError(
                HTTPStatus.CONFLICT, "NOT_RECORDING", str(error)
            ) from error
        return {
            "name": result.name,
            "seconds": round(result.seconds, 3),
            "frames": result.frames,
            "bytes": result.bytes,
        }

    @app.get("/record/status", dependencies=authorized)
    def record_status() -> dict[str, Any]:
        """Whether a recording runs and how far it is."""
        status = active_recorder.status()
        return {
            "recording": status.recording,
            "name": status.name,
            "elapsed_seconds": round(status.elapsed_seconds, 3),
            "frames": status.frames,
            "max_seconds": status.max_seconds,
        }

    @app.get("/recordings", dependencies=authorized)
    def recordings() -> dict[str, Any]:
        """Finished recordings, newest first."""
        return {
            "recordings": [describe_file(file) for file in store.list_files()]
        }

    def checked_name(name: str) -> str:
        try:
            return check_name(name)
        except InvalidNameError as error:
            raise ApiError(
                HTTPStatus.BAD_REQUEST, "INVALID_NAME", str(error)
            ) from error

    def refuse_busy(name: str) -> None:
        if active_recorder.is_recording(name):
            raise ApiError(
                HTTPStatus.CONFLICT, "FILE_BUSY", f"{name} is being recorded"
            )

    # The ``path`` converter also captures names with slashes, so a name
    # such as ``..%2F.env`` reaches the name check and gets 400 instead
    # of falling through to a routing 404.
    @app.post("/recordings/{name:path}/archive", dependencies=authorized)
    def archive(request: Request, name: str) -> dict[str, Any]:
        """Move a recording into ``archive/``."""
        access_logger.info("archive %r from %s", name, client_address(request))
        valid = checked_name(name)
        refuse_busy(valid)
        try:
            target = store.archive(valid)
        except FileNotFoundError as error:
            raise ApiError(
                HTTPStatus.NOT_FOUND, "NOT_FOUND", f"no recording {valid}"
            ) from error
        except ArchiveExistsError as error:
            raise ApiError(
                HTTPStatus.CONFLICT,
                "ARCHIVE_EXISTS",
                f"archive/ already has {valid}",
            ) from error
        return {"name": valid, "archived": True, "path": target.as_posix()}

    def finished_path(name: str) -> Path:
        valid = checked_name(name)
        refuse_busy(valid)
        try:
            return store.find(valid)
        except FileNotFoundError as error:
            raise ApiError(
                HTTPStatus.NOT_FOUND, "NOT_FOUND", f"no recording {valid}"
            ) from error

    def make_view(zoom: float, region: str | None) -> View:
        try:
            parsed = None if region is None else parse_region(region)
            return View(zoom=zoom, region=parsed)
        except ValueError as error:
            raise ApiError(
                HTTPStatus.UNPROCESSABLE_ENTITY, "INVALID_ARGUMENT", str(error)
            ) from error

    def run_extraction(render: Callable[[], bytes]) -> bytes:
        try:
            return render()
        except UnreadableVideoError as error:
            raise ApiError(
                HTTPStatus.INTERNAL_SERVER_ERROR, "UNREADABLE_FILE", str(error)
            ) from error
        except ValueError as error:
            # An empty time range, or a region too small for this file.
            raise ApiError(
                HTTPStatus.UNPROCESSABLE_ENTITY, "INVALID_ARGUMENT", str(error)
            ) from error

    @app.get("/recordings/{name:path}/sheet", dependencies=authorized)
    def sheet(
        request: Request,
        name: str,
        count: FrameCount = default_frame_count,
        mode: FrameMode = "uniform",
        start: Seconds = None,
        end: Seconds = None,
        width: Annotated[
            int, Query(ge=min_sheet_width, le=max_sheet_width)
        ] = default_sheet_width,
        zoom: Annotated[float, Query(ge=min_zoom, le=max_zoom)] = min_zoom,
        region: RegionText = None,
    ) -> Response:
        """One JPEG with frames of a recording in a labelled grid."""
        access_logger.info(
            "sheet %r from %s count=%d mode=%s start=%s end=%s"
            " zoom=%.2f region=%s",
            name,
            client_address(request),
            count,
            mode,
            start,
            end,
            zoom,
            region,
        )
        view = make_view(zoom, region)
        path = finished_path(name)
        content = run_extraction(
            lambda: render_sheet(path, count, mode, start, end, width, view)
        )
        return Response(
            content=content, media_type="image/jpeg", headers=no_store_headers
        )

    @app.get("/recordings/{name:path}/frames", dependencies=authorized)
    def frames(
        request: Request,
        name: str,
        count: FrameCount = default_frame_count,
        mode: FrameMode = "uniform",
        start: Seconds = None,
        end: Seconds = None,
        max_width: Annotated[
            int, Query(ge=min_capture_width, le=max_capture_width)
        ] = default_capture_width,
        zoom: Annotated[float, Query(ge=min_zoom, le=max_zoom)] = min_zoom,
        region: RegionText = None,
    ) -> Response:
        """A zip of frames of a recording, with ``index.json``."""
        access_logger.info(
            "frames %r from %s count=%d mode=%s start=%s end=%s"
            " zoom=%.2f region=%s",
            name,
            client_address(request),
            count,
            mode,
            start,
            end,
            zoom,
            region,
        )
        view = make_view(zoom, region)
        path = finished_path(name)
        content = run_extraction(
            lambda: render_frames_zip(
                path, count, mode, start, end, max_width, view
            )
        )
        return Response(
            content=content,
            media_type="application/zip",
            headers=no_store_headers,
        )

    @app.get("/recordings/{name:path}", dependencies=authorized)
    def download(request: Request, name: str) -> FileResponse:
        """Send one finished recording."""
        access_logger.info("download %r from %s", name, client_address(request))
        valid = checked_name(name)
        refuse_busy(valid)
        try:
            path = store.find(valid)
        except FileNotFoundError as error:
            raise ApiError(
                HTTPStatus.NOT_FOUND, "NOT_FOUND", f"no recording {valid}"
            ) from error
        return FileResponse(
            path,
            media_type="video/mp4",
            filename=valid,
            headers=no_store_headers,
        )

    return app
