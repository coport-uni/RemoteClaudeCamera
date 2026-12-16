"""Recording routes with a fake camera and the real recorder and writer."""

from __future__ import annotations

from collections.abc import Iterator
from http import HTTPStatus
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.fakes import FakeCapture, FakeCaptureFactory, wait_until
from wincam.app import (
    create_app,
    default_record_fps,
    default_record_seconds,
)
from wincam.camera import Camera
from wincam.config import Settings
from wincam.security import min_token_length
from wincam.storage import (
    RecordingStore,
    bytes_per_megabyte,
    partial_suffix,
)

token = "ab" * (min_token_length // 2)
headers = {"Authorization": f"Bearer {token}"}
# mp4v needs even sizes; small frames keep the files tiny.
frame_size = (64, 48)
short_record = {"max_seconds": 1, "fps": 10, "max_width": 160}
settings_max_seconds = 20
long_record = {"max_seconds": settings_max_seconds, "fps": 10, "max_width": 160}
auto_stop_wait_seconds = 5.0
leftover_name = "rec_20261216_000000"


def build_settings(record_dir: Path, storage_limit_mb: int) -> Settings:
    return Settings(
        _env_file=None,
        auth_token=token,
        record_dir=record_dir,
        storage_limit_mb=storage_limit_mb,
        record_max_seconds=settings_max_seconds,
    )


def open_client(
    record_dir: Path, storage_limit_mb: int = 100
) -> Iterator[TestClient]:
    camera = Camera(
        FakeCaptureFactory(FakeCapture(size=frame_size)), warmup_frames=0
    )
    app = create_app(camera, build_settings(record_dir, storage_limit_mb))
    with TestClient(app) as client:
        yield client


@pytest.fixture
def record_dir(tmp_path: Path) -> Path:
    return tmp_path / "recordings"


@pytest.fixture
def client(record_dir: Path) -> Iterator[TestClient]:
    yield from open_client(record_dir)


def start(client: TestClient, body: dict[str, int]) -> str:
    response = client.post("/record/start", json=body, headers=headers)
    assert response.status_code == HTTPStatus.CREATED, response.text
    name: str = response.json()["name"]
    return name


def record_one_file(client: TestClient) -> str:
    name = start(client, long_record)
    response = client.post("/record/stop", headers=headers)
    assert response.status_code == HTTPStatus.OK
    return name


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/record/start"),
        ("post", "/record/stop"),
        ("get", "/record/status"),
        ("get", "/recordings"),
        ("get", "/recordings/rec_20261216_000000.mp4"),
        ("post", "/recordings/rec_20261216_000000.mp4/archive"),
    ],
)
def test_recording_routes_need_the_token(
    client: TestClient, method: str, path: str
) -> None:
    response = client.request(method, path)
    assert response.status_code == HTTPStatus.UNAUTHORIZED


def test_start_status_stop(client: TestClient) -> None:
    response = client.post("/record/start", json=long_record, headers=headers)
    assert response.status_code == HTTPStatus.CREATED
    started = response.json()
    assert set(started) == {"name", "started_at", "max_seconds", "fps"}
    status = client.get("/record/status", headers=headers).json()
    assert status["recording"] is True
    assert status["name"] == started["name"]
    assert client.get("/health").json()["recording"] is True
    stopped = client.post("/record/stop", headers=headers).json()
    assert stopped["name"] == started["name"]
    assert stopped["frames"] >= 1
    assert stopped["bytes"] > 0
    assert client.get("/record/status", headers=headers).json() == {
        "recording": False,
        "name": None,
        "elapsed_seconds": 0.0,
        "frames": 0,
        "max_seconds": None,
    }


def test_start_without_body_uses_defaults(client: TestClient) -> None:
    response = client.post("/record/start", headers=headers)
    assert response.status_code == HTTPStatus.CREATED
    assert response.json()["fps"] == default_record_fps
    # The 30 s default is capped at the configured CAM_RECORD_MAX_SECONDS.
    assert response.json()["max_seconds"] == min(
        default_record_seconds, settings_max_seconds
    )
    client.post("/record/stop", headers=headers)


def test_recording_stops_by_itself(client: TestClient) -> None:
    start(client, short_record)
    assert wait_until(
        lambda: (
            not client.get("/record/status", headers=headers).json()[
                "recording"
            ]
        ),
        auto_stop_wait_seconds,
    )


def test_second_start_is_409(client: TestClient) -> None:
    start(client, long_record)
    response = client.post("/record/start", json=long_record, headers=headers)
    assert response.status_code == HTTPStatus.CONFLICT
    assert response.json()["code"] == "ALREADY_RECORDING"
    client.post("/record/stop", headers=headers)


def test_stop_while_idle_is_409(client: TestClient) -> None:
    response = client.post("/record/stop", headers=headers)
    assert response.status_code == HTTPStatus.CONFLICT
    assert response.json()["code"] == "NOT_RECORDING"


@pytest.mark.parametrize(
    "body",
    [
        {"max_seconds": settings_max_seconds + 1},
        {"max_seconds": 0},
        {"fps": 31},
        {"max_width": 1921},
    ],
)
def test_out_of_range_start_is_422(
    client: TestClient, body: dict[str, int]
) -> None:
    response = client.post("/record/start", json=body, headers=headers)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_full_storage_is_507(record_dir: Path) -> None:
    record_dir.mkdir(parents=True)
    (record_dir / f"{leftover_name}.mp4").write_bytes(
        b"\0" * bytes_per_megabyte
    )
    for client in open_client(record_dir, storage_limit_mb=1):
        response = client.post("/record/start", headers=headers)
        assert response.status_code == HTTPStatus.INSUFFICIENT_STORAGE
        assert response.json()["code"] == "STORAGE_FULL"


def test_list_and_download(client: TestClient, record_dir: Path) -> None:
    name = record_one_file(client)
    listed = client.get("/recordings", headers=headers).json()["recordings"]
    assert [entry["name"] for entry in listed] == [name]
    assert listed[0]["seconds"] > 0
    response = client.get(f"/recordings/{name}", headers=headers)
    assert response.status_code == HTTPStatus.OK
    assert response.headers["content-type"] == "video/mp4"
    assert response.content == (record_dir / name).read_bytes()


def test_download_during_recording_is_409(client: TestClient) -> None:
    name = start(client, long_record)
    response = client.get(f"/recordings/{name}", headers=headers)
    assert response.status_code == HTTPStatus.CONFLICT
    assert response.json()["code"] == "FILE_BUSY"
    archive = client.post(f"/recordings/{name}/archive", headers=headers)
    assert archive.status_code == HTTPStatus.CONFLICT
    client.post("/record/stop", headers=headers)


@pytest.mark.parametrize(
    "path",
    [
        "/recordings/..%2F.env",
        "/recordings/rec_1.mp4",
        "/recordings/..%2F.env/archive",
    ],
)
def test_bad_names_are_400(client: TestClient, path: str) -> None:
    method = "post" if path.endswith("/archive") else "get"
    response = client.request(method, path, headers=headers)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.json()["code"] == "INVALID_NAME"


def test_missing_file_is_404(client: TestClient) -> None:
    response = client.get(f"/recordings/{leftover_name}.mp4", headers=headers)
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json()["code"] == "NOT_FOUND"


def test_archive_moves_the_file(client: TestClient, record_dir: Path) -> None:
    name = record_one_file(client)
    response = client.post(f"/recordings/{name}/archive", headers=headers)
    assert response.status_code == HTTPStatus.OK
    assert client.get("/recordings", headers=headers).json() == {
        "recordings": []
    }
    assert not (record_dir / name).exists()
    assert (record_dir / "archive" / name).is_file()


def test_start_moves_unfinished_files_to_incomplete(record_dir: Path) -> None:
    record_dir.mkdir(parents=True)
    leftover = record_dir / f"{leftover_name}{partial_suffix}"
    leftover.write_bytes(b"\0")
    for _ in open_client(record_dir):
        assert not leftover.exists()
        assert (
            RecordingStore(record_dir).incomplete_dir / leftover.name
        ).is_file()


def test_start_with_a_broken_camera_is_503(record_dir: Path) -> None:
    camera = Camera(FakeCaptureFactory(FakeCapture(opened=False)))
    app = create_app(camera, build_settings(record_dir, 100))
    with TestClient(app) as client:
        response = client.post("/record/start", headers=headers)
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert response.json()["code"] == "CAMERA_UNAVAILABLE"
