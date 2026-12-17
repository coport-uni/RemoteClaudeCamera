"""``/recordings/{name}/sheet`` and ``/recordings/{name}/frames``."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Iterator
from http import HTTPStatus
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from tests.fakes import FakeCapture, FakeCaptureFactory
from tests.videos import (
    event_frame_count,
    event_frames,
    square_appears,
    square_disappears,
    video_fps,
    write_video,
)
from wincam.app import create_app
from wincam.camera import Camera
from wincam.config import Settings
from wincam.frames import max_frame_count, min_sheet_width
from wincam.security import min_token_length

token = "ab" * (min_token_length // 2)
headers = {"Authorization": f"Bearer {token}"}
frame_size = (64, 48)
recording_name = "rec_20261217_120000.mp4"
missing_name = "rec_20261217_130000.mp4"
long_record = {"max_seconds": 20, "fps": 10, "max_width": 160}


@pytest.fixture
def record_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "recordings"
    folder.mkdir()
    write_video(folder / recording_name, event_frames())
    return folder


@pytest.fixture
def client(record_dir: Path) -> Iterator[TestClient]:
    camera = Camera(
        FakeCaptureFactory(FakeCapture(size=frame_size)), warmup_frames=0
    )
    settings = Settings(_env_file=None, auth_token=token, record_dir=record_dir)
    with TestClient(create_app(camera, settings)) as test_client:
        yield test_client


def decode(content: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    assert image is not None
    return np.asarray(image)


@pytest.mark.parametrize("route", ["sheet", "frames"])
def test_routes_need_the_token(client: TestClient, route: str) -> None:
    response = client.get(f"/recordings/{recording_name}/{route}")
    assert response.status_code == HTTPStatus.UNAUTHORIZED


def test_sheet_is_a_jpeg_of_the_requested_width(client: TestClient) -> None:
    response = client.get(
        f"/recordings/{recording_name}/sheet",
        params={"count": 4, "width": min_sheet_width},
        headers=headers,
    )
    assert response.status_code == HTTPStatus.OK, response.text
    assert response.headers["content-type"] == "image/jpeg"
    assert decode(response.content).shape[1] == min_sheet_width


def test_frames_zip_in_change_mode_finds_the_event(client: TestClient) -> None:
    response = client.get(
        f"/recordings/{recording_name}/frames",
        params={"count": 3, "mode": "change"},
        headers=headers,
    )
    assert response.status_code == HTTPStatus.OK, response.text
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        index = json.loads(archive.read("index.json"))
        for entry in index["frames"]:
            decode(archive.read(entry["file"]))
    assert index["recording"] == recording_name
    assert index["duration"] == pytest.approx(event_frame_count / video_fps)
    assert [entry["index"] for entry in index["frames"]] == [
        0,
        square_appears,
        square_disappears,
    ]


def test_time_range(client: TestClient) -> None:
    start_seconds = square_appears / video_fps
    end_seconds = square_disappears / video_fps
    response = client.get(
        f"/recordings/{recording_name}/frames",
        params={"count": 2, "start": start_seconds, "end": end_seconds},
        headers=headers,
    )
    assert response.status_code == HTTPStatus.OK, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        index = json.loads(archive.read("index.json"))
    seconds = [entry["seconds"] for entry in index["frames"]]
    assert seconds == [start_seconds, end_seconds]


@pytest.mark.parametrize(
    "params",
    [
        {"count": 0},
        {"count": max_frame_count + 1},
        {"mode": "random"},
        {"start": -1},
        {"start": 100},
        {"start": 3, "end": 2},
    ],
)
def test_bad_arguments_are_422(
    client: TestClient, params: dict[str, int | str]
) -> None:
    response = client.get(
        f"/recordings/{recording_name}/sheet", params=params, headers=headers
    )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


@pytest.mark.parametrize("route", ["sheet", "frames"])
def test_bad_name_is_400(client: TestClient, route: str) -> None:
    response = client.get(f"/recordings/..%2F.env/{route}", headers=headers)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.json()["code"] == "INVALID_NAME"


def test_missing_file_is_404(client: TestClient) -> None:
    response = client.get(f"/recordings/{missing_name}/sheet", headers=headers)
    assert response.status_code == HTTPStatus.NOT_FOUND


def test_unreadable_file_is_500(client: TestClient, record_dir: Path) -> None:
    (record_dir / missing_name).write_bytes(b"not a video")
    response = client.get(f"/recordings/{missing_name}/sheet", headers=headers)
    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert response.json()["code"] == "UNREADABLE_FILE"


def test_file_being_recorded_is_409(client: TestClient) -> None:
    started = client.post("/record/start", json=long_record, headers=headers)
    assert started.status_code == HTTPStatus.CREATED
    name = started.json()["name"]
    response = client.get(f"/recordings/{name}/sheet", headers=headers)
    assert response.status_code == HTTPStatus.CONFLICT
    assert response.json()["code"] == "FILE_BUSY"
    client.post("/record/stop", headers=headers)


def test_download_route_still_serves_the_file(
    client: TestClient, record_dir: Path
) -> None:
    response = client.get(f"/recordings/{recording_name}", headers=headers)
    assert response.status_code == HTTPStatus.OK
    assert response.content == (record_dir / recording_name).read_bytes()


def test_zoom_crops_the_frames(client: TestClient) -> None:
    response = client.get(
        f"/recordings/{recording_name}/frames",
        params={"count": 1, "zoom": 2},
        headers=headers,
    )
    assert response.status_code == HTTPStatus.OK, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        index = json.loads(archive.read("index.json"))
        image = decode(archive.read(index["frames"][0]["file"]))
    assert index["zoom"] == 2
    assert image.shape[1] == frame_size[0] // 2


def test_zoom_out_of_range_is_422(client: TestClient) -> None:
    response = client.get(
        f"/recordings/{recording_name}/sheet",
        params={"zoom": 5},
        headers=headers,
    )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_region_crops_the_frames(client: TestClient) -> None:
    response = client.get(
        f"/recordings/{recording_name}/frames",
        params={"count": 1, "region": "0,0,0.5,0.5"},
        headers=headers,
    )
    assert response.status_code == HTTPStatus.OK, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        index = json.loads(archive.read("index.json"))
        image = decode(archive.read(index["frames"][0]["file"]))
    assert index["region"] == "0,0,0.5,0.5"
    width, height = frame_size
    assert image.shape[:2] == (height // 2, width // 2)


@pytest.mark.parametrize(
    "params",
    [
        {"region": "1,2"},
        {"region": "0,0,0.5,0.5", "zoom": 2},
        {"region": "0,0,0.1,0.1"},
    ],
)
def test_bad_regions_are_422(
    client: TestClient, params: dict[str, int | str]
) -> None:
    response = client.get(
        f"/recordings/{recording_name}/sheet", params=params, headers=headers
    )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert response.json()["code"] == "INVALID_ARGUMENT"
