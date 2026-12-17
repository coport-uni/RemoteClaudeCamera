"""API tests with a fake camera: every route, auth and error code."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from http import HTTPStatus
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from tests.fakes import FakeCapture, FakeCaptureFactory
from wincam import __main__ as server_main
from wincam import __version__
from wincam.app import create_app
from wincam.camera import Camera
from wincam.config import Settings
from wincam.imaging import Frame, render
from wincam.security import InvalidTokenError, min_token_length

token = "ab" * (min_token_length // 2)
wrong_token = "cd" * (min_token_length // 2)
camera_size = (1280, 720)
camera_modes = ((640, 480), (1280, 720))
jpeg_start_marker = b"\xff\xd8"
small_width = 640
zoom_two = 2.0
# Mean absolute difference allowed between a decoded JPEG and the
# image it was encoded from; quality 95 stays well inside it.
jpeg_tolerance = 3.0
high_quality = 95


def make_gradient() -> Frame:
    """Background whose pixels change across the frame."""
    width, height = camera_size
    columns, rows = np.meshgrid(np.arange(width), np.arange(height))
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[..., 0] = (columns * 255 // (width - 1)).astype(np.uint8)
    image[..., 1] = (rows * 255 // (height - 1)).astype(np.uint8)
    return image


def build_settings(record_dir: Path, auth_token: str = token) -> Settings:
    return Settings(
        _env_file=None,
        auth_token=auth_token,
        name="bench",
        record_dir=record_dir,
    )


def build_client(device: FakeCapture, record_dir: Path) -> Iterator[TestClient]:
    camera = Camera(FakeCaptureFactory(device), warmup_frames=1)
    app = create_app(camera, build_settings(record_dir))
    with TestClient(app) as client:
        yield client


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    device = FakeCapture(
        size=camera_size, modes=camera_modes, background=make_gradient()
    )
    yield from build_client(device, tmp_path / "recordings")


@pytest.fixture
def broken_client(tmp_path: Path) -> Iterator[TestClient]:
    yield from build_client(FakeCapture(opened=False), tmp_path / "recordings")


def auth(value: str = token) -> dict[str, str]:
    return {"Authorization": f"Bearer {value}"}


def decode(data: bytes) -> Frame:
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    return np.asarray(image, dtype=np.uint8)


@pytest.mark.parametrize("path", ["/camera", "/capture"])
def test_missing_token_is_401(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == HTTPStatus.UNAUTHORIZED
    assert response.json() == {
        "error": "missing or wrong token",
        "code": "UNAUTHORIZED",
    }
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("path", ["/camera", "/capture"])
def test_wrong_token_is_401(client: TestClient, path: str) -> None:
    response = client.get(path, headers=auth(wrong_token))
    assert response.status_code == HTTPStatus.UNAUTHORIZED
    assert response.json()["code"] == "UNAUTHORIZED"


def test_health_needs_no_token_and_hides_device_details(
    client: TestClient,
) -> None:
    response = client.get("/health")
    assert response.status_code == HTTPStatus.OK
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "name": "bench",
        "recording": False,
    }


def test_capture_returns_a_fresh_jpeg(client: TestClient) -> None:
    response = client.get("/capture", headers=auth())
    assert response.status_code == HTTPStatus.OK
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.content[: len(jpeg_start_marker)] == jpeg_start_marker
    assert response.headers["X-Frame-Size"] == "1280x720"
    captured_at = datetime.fromisoformat(response.headers["X-Captured-At"])
    assert captured_at.tzinfo is not None


def test_max_width_sets_the_photo_width(client: TestClient) -> None:
    response = client.get(
        "/capture", params={"max_width": small_width}, headers=auth()
    )
    image = decode(response.content)
    width, height = camera_size
    assert image.shape[:2] == (height * small_width // width, small_width)


def test_zoom_two_shows_the_centre(client: TestClient) -> None:
    response = client.get(
        "/capture",
        params={"zoom": zoom_two, "quality": high_quality},
        headers=auth(),
    )
    expected = render(make_gradient(), zoom_two, camera_size[0])
    difference = np.abs(
        decode(response.content).astype(np.int16) - expected.astype(np.int16)
    )
    assert float(difference.mean()) < jpeg_tolerance


@pytest.mark.parametrize(
    "params",
    [
        {"zoom": 9},
        {"zoom": 0.5},
        {"max_width": 100},
        {"max_width": 4000},
        {"quality": 0},
        {"quality": 101},
    ],
)
def test_out_of_range_arguments_are_422(
    client: TestClient, params: dict[str, float]
) -> None:
    response = client.get("/capture", params=params, headers=auth())
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_camera_failure_is_503(broken_client: TestClient) -> None:
    response = broken_client.get("/capture", headers=auth())
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    body = response.json()
    assert body["code"] == "CAMERA_UNAVAILABLE"
    assert "cannot open the camera" in body["error"]


def test_camera_info_lists_sizes(client: TestClient) -> None:
    response = client.get("/camera", headers=auth())
    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["supported_sizes"] == [
        {"width": width, "height": height} for width, height in camera_modes
    ]
    assert body["backend"] == "dshow"
    assert body["open"] is True


def test_camera_info_failure_is_503(broken_client: TestClient) -> None:
    response = broken_client.get("/camera", headers=auth())
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert response.json()["code"] == "CAMERA_UNAVAILABLE"


@pytest.mark.parametrize("weak_token", ["", "abc"])
def test_app_refuses_to_start_without_a_valid_token(
    weak_token: str, tmp_path: Path
) -> None:
    camera = Camera(FakeCaptureFactory())
    with pytest.raises(InvalidTokenError):
        create_app(camera, build_settings(tmp_path, weak_token))


@pytest.mark.usefixtures("restore_root_logger")
def test_server_exits_with_a_message_without_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CAM_AUTH_TOKEN", raising=False)
    assert server_main.main() == server_main.exit_config_error
    assert "CAM_AUTH_TOKEN" in capsys.readouterr().err
