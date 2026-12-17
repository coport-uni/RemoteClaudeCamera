"""tools/cam.py against a real HTTP server backed by a fake camera."""

from __future__ import annotations

import ast
import importlib.util
import socket
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
import uvicorn

from tests.fakes import FakeCapture, FakeCaptureFactory, wait_until
from tests.videos import (
    event_frames,
    square_appears,
    square_disappears,
    video_fps,
    write_video,
)
from wincam.app import create_app
from wincam.camera import Camera
from wincam.config import Settings
from wincam.security import min_token_length
from wincam.storage import bytes_per_megabyte

cam_path = Path(__file__).resolve().parents[2] / "tools" / "cam.py"
token = "ab" * (min_token_length // 2)
wrong_token = "cd" * (min_token_length // 2)
jpeg_start_marker = b"\xff\xd8"
frame_size = (64, 48)
server_start_seconds = 10.0
series_count = 3
default_limit_mb = 100
event_name = "rec_20261217_120000.mp4"


def load_cam() -> ModuleType:
    spec = importlib.util.spec_from_file_location("cam", cam_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cam = load_cam()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def serve(camera: Camera, record_dir: Path, limit_mb: int) -> Iterator[str]:
    """Run the app with uvicorn in a thread and yield its URL."""
    settings = Settings(
        _env_file=None,
        auth_token=token,
        name="bench",
        record_dir=record_dir,
        storage_limit_mb=limit_mb,
    )
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(camera, settings),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    assert wait_until(lambda: server.started, server_start_seconds)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(server_start_seconds)


@pytest.fixture
def record_dir(tmp_path: Path) -> Path:
    return tmp_path / "recordings"


@pytest.fixture
def url(record_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    camera = Camera(
        FakeCaptureFactory(FakeCapture(size=frame_size)), warmup_frames=0
    )
    for address in serve(camera, record_dir, default_limit_mb):
        monkeypatch.setenv("CAM_URL", address)
        monkeypatch.setenv("CAM_TOKEN", token)
        yield address


def run(*argv: str) -> int:
    code: int = cam.main(list(argv))
    return code


def test_only_standard_library_modules_are_imported() -> None:
    tree = ast.parse(cam_path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module.split(".")[0])
    allowed = set(sys.stdlib_module_names) | {"__future__"}
    assert modules <= allowed, modules - allowed


def test_health(url: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("health") == cam.exit_success
    assert "bench" in capsys.readouterr().out


def test_snap_saves_a_jpeg_and_never_overwrites(
    url: str, tmp_path: Path
) -> None:
    target = tmp_path / "out" / "snap.jpg"
    assert run("snap", str(target)) == cam.exit_success
    first = target.read_bytes()
    assert first[: len(jpeg_start_marker)] == jpeg_start_marker
    assert run("snap", str(target), "--zoom", "2") == cam.exit_success
    assert target.read_bytes() == first
    assert (tmp_path / "out" / "snap_1.jpg").is_file()


def test_bad_zoom_is_a_usage_error(url: str, tmp_path: Path) -> None:
    code = run("snap", str(tmp_path / "x.jpg"), "--zoom", "9")
    assert code == cam.exit_usage_error


def test_series_saves_numbered_photos(url: str, tmp_path: Path) -> None:
    folder = tmp_path / "series"
    code = run(
        "series", str(folder), "--count", str(series_count), "--interval", "0"
    )
    assert code == cam.exit_success
    assert len(list(folder.glob("series_*.jpg"))) == series_count


def test_record_starts_waits_stops_and_downloads(
    url: str, tmp_path: Path
) -> None:
    target = tmp_path / "clip.mp4"
    assert run("record", str(target), "--seconds", "1") == cam.exit_success
    assert target.stat().st_size > 0


def test_record_start_stop_and_conflicts(
    url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run("record-start", "--max-seconds", "30") == cam.exit_success
    name = capsys.readouterr().out.strip()
    assert run("status") == cam.exit_success
    assert name in capsys.readouterr().out
    assert run("record-start") == cam.exit_conflict
    assert run("record-stop") == cam.exit_success
    assert name in capsys.readouterr().out
    assert run("record-stop") == cam.exit_conflict
    assert run("status") == cam.exit_success
    assert "not recording" in capsys.readouterr().out


def test_list_fetch_and_archive(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run("record-start", "--max-seconds", "30")
    name = capsys.readouterr().out.strip()
    run("record-stop")
    assert run("list") == cam.exit_success
    assert name in capsys.readouterr().out
    target = tmp_path / "fetched.mp4"
    assert run("fetch", name, str(target)) == cam.exit_success
    assert target.stat().st_size > 0
    assert run("archive", name) == cam.exit_success
    assert run("fetch", name, str(tmp_path / "gone.mp4")) == (
        cam.exit_other_error
    )


def test_sheet_and_frames(
    record_dir: Path,
    url: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_video(record_dir / event_name, event_frames())
    sheet = tmp_path / "sheet.jpg"
    assert run("sheet", event_name, str(sheet)) == cam.exit_success
    assert sheet.read_bytes()[:2] == jpeg_start_marker
    capsys.readouterr()
    folder = tmp_path / "frames"
    code = run(
        "frames", event_name, str(folder), "--count", "3", "--mode", "change"
    )
    assert code == cam.exit_success
    lines = capsys.readouterr().out.strip().splitlines()
    frame_lines = [line for line in lines if ".jpg" in line]
    expected_seconds = [
        0.0,
        square_appears / video_fps,
        square_disappears / video_fps,
    ]
    assert len(frame_lines) == len(expected_seconds)
    for line, seconds in zip(frame_lines, expected_seconds, strict=True):
        path = Path(line.split()[0])
        assert path.read_bytes()[:2] == jpeg_start_marker
        assert f"t={seconds:.3f}s" in line
        assert "change=" in line
    # Running again keeps the first files and writes numbered new ones.
    assert run(
        "frames", event_name, str(folder), "--count", "3", "--zoom", "2"
    ) == (cam.exit_success)
    assert len(list(folder.glob("*.jpg"))) == 2 * len(expected_seconds)


def test_bad_name_is_a_usage_error(url: str, tmp_path: Path) -> None:
    code = run("fetch", "../.env", str(tmp_path / "x"))
    assert code == cam.exit_usage_error


def test_wrong_token_is_exit_4(
    url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("CAM_TOKEN", wrong_token)
    assert run("snap", str(tmp_path / "x.jpg")) == cam.exit_auth_failed


def test_token_with_trailing_newline_still_works(
    url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A token piped on Windows arrives as "<token>\r".
    monkeypatch.setenv("CAM_TOKEN", f" {token}\r\n")
    assert run("snap", str(tmp_path / "x.jpg")) == cam.exit_success


def test_bad_token_characters_never_echo_the_token(
    url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    half = len(token) // 2
    monkeypatch.setenv("CAM_TOKEN", f"{token[:half]}\r{token[half:]}")
    assert run("snap", str(tmp_path / "x.jpg")) == cam.exit_auth_failed
    captured = capsys.readouterr()
    assert token[:half] not in captured.err + captured.out
    assert not (tmp_path / "x.jpg").exists()


def test_url_option_overrides_the_environment(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CAM_URL", f"http://127.0.0.1:{free_port()}")
    assert run("--url", url, "health") == cam.exit_success


def test_unreachable_server_is_exit_3_in_one_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CAM_URL", f"http://127.0.0.1:{free_port()}")
    monkeypatch.setenv("CAM_TOKEN", token)
    started = time.monotonic()
    assert run("health") == cam.exit_unreachable
    assert time.monotonic() - started < cam.connect_timeout_seconds
    error = capsys.readouterr().err
    assert error.count("\n") == 1


def test_missing_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CAM_URL", raising=False)
    monkeypatch.setenv("CAM_TOKEN", token)
    assert run("health") == cam.exit_usage_error
    monkeypatch.setenv("CAM_URL", "http://127.0.0.1:1")
    monkeypatch.delenv("CAM_TOKEN", raising=False)
    assert run("health") == cam.exit_auth_failed


def test_unknown_command_is_a_usage_error() -> None:
    assert run("dance") == cam.exit_usage_error


def test_camera_unavailable_is_exit_5(
    record_dir: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    broken = Camera(FakeCaptureFactory(FakeCapture(opened=False)))
    for address in serve(broken, record_dir, default_limit_mb):
        monkeypatch.setenv("CAM_URL", address)
        monkeypatch.setenv("CAM_TOKEN", token)
        code = run("snap", str(tmp_path / "x.jpg"))
    assert code == cam.exit_camera_unavailable


def test_storage_full_is_exit_7(
    record_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_dir.mkdir(parents=True)
    filler = record_dir / "rec_20261216_000000.mp4"
    filler.write_bytes(b"\0" * bytes_per_megabyte)
    camera = Camera(
        FakeCaptureFactory(FakeCapture(size=frame_size)), warmup_frames=0
    )
    for address in serve(camera, record_dir, limit_mb=1):
        monkeypatch.setenv("CAM_URL", address)
        monkeypatch.setenv("CAM_TOKEN", token)
        code = run("record-start")
    assert code == cam.exit_storage_full
