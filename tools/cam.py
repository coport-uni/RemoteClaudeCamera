"""Command-line client for the wincam server (spec §8).

Claude Code runs this on the machine that wants to see through the
laptop's webcam. It uses the Python standard library only, so it needs
nothing but Python 3.10 or newer.

The server address and token come from the environment only:

    CAM_URL=http://192.168.0.42:8579
    CAM_TOKEN=<the server's CAM_AUTH_TOKEN>

``--url`` points one call at another server. Output files are never
overwritten: if the path exists, the file is saved as ``name_1.jpg``,
``name_2.jpg`` and so on, and the path actually written is printed.

Exit codes:
    0 success, 1 other error, 2 usage error, 3 server unreachable,
    4 authentication failed, 5 camera unavailable, 6 state conflict
    (for example already recording), 7 server storage full.
"""

from __future__ import annotations

import argparse
import http.client
import io
import json
import os
import sys
import time
import urllib.parse
import zipfile
from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path
from typing import Any

exit_success = 0
exit_other_error = 1
exit_usage_error = 2
exit_unreachable = 3
exit_auth_failed = 4
exit_camera_unavailable = 5
exit_conflict = 6
exit_storage_full = 7

connect_timeout_seconds = 10.0
# Opening a closed camera takes about 2 s and the first /camera call
# probes sizes for about 6 s, so reads may take longer than connecting.
read_timeout_seconds = 30.0
status_poll_seconds = 0.5
record_grace_seconds = 15.0
min_series_count = 1
max_numbered_names = 10000
# Characters an HTTP header value can carry safely: printable ASCII
# without the space.
token_first_char = "!"
token_last_char = "~"
default_frame_count = 8
zip_index_name = "index.json"

status_exit_codes: dict[int, int] = {
    HTTPStatus.BAD_REQUEST: exit_usage_error,
    HTTPStatus.UNAUTHORIZED: exit_auth_failed,
    HTTPStatus.CONFLICT: exit_conflict,
    HTTPStatus.UNPROCESSABLE_ENTITY: exit_usage_error,
    HTTPStatus.SERVICE_UNAVAILABLE: exit_camera_unavailable,
    HTTPStatus.INSUFFICIENT_STORAGE: exit_storage_full,
}


class CamError(Exception):
    """A failure reported to the user as one line and an exit code."""

    def __init__(self, exit_code: int, message: str) -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.message = message


def clean_token(token: str) -> str:
    """Strip surrounding whitespace and check the token can be sent.

    A token pasted or piped on Windows often ends in ``\\r``; http.client
    then rejects the header and quotes it, token included, in the error.

    Raises:
        CamError: If the token is empty or has characters other than
            printable ASCII. The message never contains the token.
    """
    cleaned = token.strip()
    if not cleaned:
        raise CamError(exit_auth_failed, "CAM_TOKEN is not set")
    if not all(token_first_char <= char <= token_last_char for char in cleaned):
        raise CamError(
            exit_auth_failed,
            "CAM_TOKEN has spaces or control characters; copy it again",
        )
    return cleaned


class Client:
    """Minimal HTTP client for the wincam API.

    Args:
        base_url: Server address such as ``http://192.168.0.42:8579``.
        token: The server's ``CAM_AUTH_TOKEN``.
    """

    def __init__(self, base_url: str, token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = clean_token(token)
        parts = urllib.parse.urlsplit(self.base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise CamError(
                exit_usage_error, f"CAM_URL is not an http URL: {base_url!r}"
            )
        self._scheme = parts.scheme
        self._host = parts.hostname
        self._port = parts.port
        self._prefix = parts.path.rstrip("/")

    def get_json(self, path: str) -> dict[str, Any]:
        """GET a JSON resource."""
        return self._json(self._request("GET", path))

    def post_json(
        self, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """POST an optional JSON body and return the JSON answer."""
        return self._json(self._request("POST", path, body))

    def get_bytes(self, path: str) -> bytes:
        """GET a binary resource such as a JPEG or an mp4."""
        return self._request("GET", path)

    def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> bytes:
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Authorization": f"Bearer {self.token}"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        connection_class = (
            http.client.HTTPSConnection
            if self._scheme == "https"
            else http.client.HTTPConnection
        )
        connection = connection_class(
            self._host, self._port, timeout=connect_timeout_seconds
        )
        try:
            try:
                connection.connect()
            except OSError as error:
                raise CamError(
                    exit_unreachable,
                    f"cannot reach the camera server at {self.base_url}:"
                    f" {error}",
                ) from error
            # Connecting may take 10 s at most; reading the answer may
            # take longer (camera open, size probe, large downloads).
            if connection.sock is not None:
                connection.sock.settimeout(read_timeout_seconds)
            try:
                connection.request(
                    method, self._prefix + path, body=data, headers=headers
                )
                response = connection.getresponse()
                content = response.read()
            except (OSError, http.client.HTTPException) as error:
                raise CamError(
                    exit_unreachable,
                    f"lost the connection to {self.base_url}: {error}",
                ) from error
            except ValueError:
                # http.client puts the rejected header value, which may
                # be the token, into this message; never show it.
                raise CamError(
                    exit_other_error, "could not build the HTTP request"
                ) from None
        finally:
            connection.close()
        if response.status >= HTTPStatus.BAD_REQUEST:
            raise http_error(response.status, content)
        return content

    @staticmethod
    def _json(content: bytes) -> dict[str, Any]:
        try:
            parsed = json.loads(content)
        except ValueError as error:
            raise CamError(
                exit_other_error, "the server sent an answer that is not JSON"
            ) from error
        if not isinstance(parsed, dict):
            raise CamError(exit_other_error, "unexpected answer from server")
        return parsed


def http_error(status: int, content: bytes) -> CamError:
    """Turn an HTTP error answer into a ``CamError``."""
    message = f"HTTP {status}"
    try:
        body = json.loads(content)
    except ValueError:
        body = None
    if isinstance(body, dict):
        if "error" in body:
            message = f"{body.get('code', message)}: {body['error']}"
        elif "detail" in body:
            message = f"invalid argument: {first_detail(body['detail'])}"
    exit_code = status_exit_codes.get(status, exit_other_error)
    return CamError(exit_code, message)


def first_detail(detail: Any) -> str:
    """Shorten a FastAPI validation error to its first message."""
    if isinstance(detail, list) and detail:
        item = detail[0]
        if isinstance(item, dict):
            location = ".".join(str(part) for part in item.get("loc", []))
            return f"{location}: {item.get('msg', '')}".strip(": ")
    return str(detail)


def free_path(path: Path) -> Path:
    """Return ``path``, or the first free ``stem_N`` name next to it."""
    if not path.exists():
        return path
    for number in range(1, max_numbered_names):
        candidate = path.with_name(f"{path.stem}_{number}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise CamError(exit_other_error, f"no free file name next to {path}")


def save(path: Path, content: bytes) -> Path:
    """Write a new file without replacing an existing one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    while True:
        target = free_path(path)
        try:
            with target.open("xb") as handle:
                handle.write(content)
            return target
        except FileExistsError:
            continue


def capture_query(zoom: float | None, width: int | None) -> str:
    """Build the query string of ``/capture``."""
    parameters: dict[str, str] = {}
    if zoom is not None:
        parameters["zoom"] = str(zoom)
    if width is not None:
        parameters["max_width"] = str(width)
    if not parameters:
        return ""
    return "?" + urllib.parse.urlencode(parameters)


def command_health(client: Client, _: argparse.Namespace) -> None:
    """Print one line about the server."""
    health = client.get_json("/health")
    recording = "recording" if health.get("recording") else "idle"
    print(
        f"{health.get('status')}: {health.get('name')}"
        f" wincam {health.get('version')}, {recording}"
    )


def command_snap(client: Client, arguments: argparse.Namespace) -> None:
    """Save one photo."""
    query = capture_query(arguments.zoom, arguments.width)
    path = save(arguments.file, client.get_bytes("/capture" + query))
    print(f"{path} {path.stat().st_size} bytes")


def command_series(client: Client, arguments: argparse.Namespace) -> None:
    """Save ``count`` photos ``interval`` seconds apart."""
    if arguments.count < min_series_count:
        raise CamError(exit_usage_error, "--count must be at least 1")
    if arguments.interval < 0:
        raise CamError(exit_usage_error, "--interval must not be negative")
    query = capture_query(arguments.zoom, arguments.width)
    digits = len(str(arguments.count))
    started = time.monotonic()
    for index in range(arguments.count):
        due = started + index * arguments.interval
        time.sleep(max(0.0, due - time.monotonic()))
        target = arguments.folder / f"series_{index + 1:0{digits}d}.jpg"
        path = save(target, client.get_bytes("/capture" + query))
        print(path)


def start_recording(client: Client, max_seconds: int | None) -> str:
    body = None if max_seconds is None else {"max_seconds": max_seconds}
    started = client.post_json("/record/start", body)
    name: str = started["name"]
    return name


def command_record(client: Client, arguments: argparse.Namespace) -> None:
    """Record ``seconds`` on the server, then download the file.

    The server stops by itself at ``max_seconds``; the client waits for
    that instead of sending a stop at the same moment, so the two never
    race.
    """
    if arguments.seconds < 1:
        raise CamError(exit_usage_error, "--seconds must be at least 1")
    name = start_recording(client, arguments.seconds)
    deadline = time.monotonic() + arguments.seconds + record_grace_seconds
    try:
        while True:
            status = client.get_json("/record/status")
            if not status.get("recording") or status.get("name") != name:
                break
            if time.monotonic() > deadline:
                raise CamError(exit_other_error, f"{name} did not stop in time")
            time.sleep(status_poll_seconds)
    except KeyboardInterrupt:
        client.post_json("/record/stop")
        raise
    path = save(arguments.file, client.get_bytes(f"/recordings/{name}"))
    print(f"{path} {path.stat().st_size} bytes, {name}")


def command_record_start(client: Client, arguments: argparse.Namespace) -> None:
    """Start a recording and print the server's file name."""
    print(start_recording(client, arguments.max_seconds))


def command_record_stop(client: Client, _: argparse.Namespace) -> None:
    """Stop the recording and print its length."""
    result = client.post_json("/record/stop")
    print(
        f"{result['name']} {result['seconds']} s,"
        f" {result['frames']} frames, {result['bytes']} bytes"
    )


def command_status(client: Client, _: argparse.Namespace) -> None:
    """Print one line about the recording state."""
    status = client.get_json("/record/status")
    if not status.get("recording"):
        print("not recording")
        return
    print(
        f"recording {status['name']}: {status['elapsed_seconds']} s"
        f" of {status['max_seconds']} s, {status['frames']} frames"
    )


def command_list(client: Client, _: argparse.Namespace) -> None:
    """Print the server's recordings, newest first."""
    recordings = client.get_json("/recordings").get("recordings", [])
    if not recordings:
        print("no recordings")
    for entry in recordings:
        seconds = entry.get("seconds")
        length = "?" if seconds is None else f"{seconds} s"
        print(f"{entry['name']} {entry['bytes']} bytes {length}")


def command_fetch(client: Client, arguments: argparse.Namespace) -> None:
    """Download one recording."""
    content = client.get_bytes(
        "/recordings/" + urllib.parse.quote(arguments.name, safe="")
    )
    path = save(arguments.file, content)
    print(f"{path} {path.stat().st_size} bytes")


def frame_query(arguments: argparse.Namespace, width_name: str) -> str:
    """Build the query string of ``/sheet`` and ``/frames``."""
    parameters: dict[str, str] = {
        "count": str(arguments.count),
        "mode": arguments.mode,
    }
    for key in ("start", "end", "zoom", "region"):
        value = getattr(arguments, key)
        if value is not None:
            parameters[key] = str(value)
    if arguments.width is not None:
        parameters[width_name] = str(arguments.width)
    return "?" + urllib.parse.urlencode(parameters)


def recording_path(name: str, route: str) -> str:
    return f"/recordings/{urllib.parse.quote(name, safe='')}/{route}"


def command_sheet(client: Client, arguments: argparse.Namespace) -> None:
    """Save one JPEG with frames of a recording in a labelled grid."""
    query = frame_query(arguments, "width")
    content = client.get_bytes(recording_path(arguments.name, "sheet") + query)
    path = save(arguments.file, content)
    print(f"{path} {path.stat().st_size} bytes")


def command_frames(client: Client, arguments: argparse.Namespace) -> None:
    """Save frames of a recording as JPEGs, one line per frame."""
    query = frame_query(arguments, "max_width")
    content = client.get_bytes(recording_path(arguments.name, "frames") + query)
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            index = json.loads(archive.read(zip_index_name))
            images = {
                entry["file"]: archive.read(entry["file"])
                for entry in index["frames"]
            }
    except (zipfile.BadZipFile, KeyError, ValueError) as error:
        raise CamError(
            exit_other_error, "the server sent a broken frames archive"
        ) from error
    folder: Path = arguments.folder
    for entry in index["frames"]:
        file_name = entry["file"]
        # Names come from the server; refuse any that would leave the
        # folder.
        if Path(file_name).name != file_name:
            raise CamError(exit_other_error, f"bad file name {file_name!r}")
        path = save(folder / file_name, images[file_name])
        line = f"{path} t={entry['seconds']:.3f}s"
        if entry.get("change") is not None:
            line += f" change={entry['change']:.1f}"
        print(line)
    print(
        f"{len(index['frames'])} frames of {index['recording']},"
        f" {index['duration']:.3f} s, mode {index['mode']}"
    )


def command_archive(client: Client, arguments: argparse.Namespace) -> None:
    """Move one recording into the server's archive folder."""
    quoted = urllib.parse.quote(arguments.name, safe="")
    client.post_json(f"/recordings/{quoted}/archive")
    print(f"archived {arguments.name}")


class Parser(argparse.ArgumentParser):
    """Argument parser that reports errors as exit code 2 in one line."""

    def error(self, message: str) -> Any:
        """Raise instead of printing the usage block."""
        raise CamError(exit_usage_error, f"usage error: {message}")


def build_parser() -> Parser:
    """Describe the ten commands of spec §8."""
    parser = Parser(prog="cam.py", description=__doc__.splitlines()[0])
    parser.add_argument("--url", help="server for this call only")
    commands = parser.add_subparsers(
        dest="command", required=True, parser_class=Parser
    )

    commands.add_parser("health", help="check the server")

    snap = commands.add_parser("snap", help="save one photo")
    snap.add_argument("file", type=Path)
    snap.add_argument("--zoom", type=float)
    snap.add_argument("--width", type=int)

    series = commands.add_parser("series", help="save photos over time")
    series.add_argument("folder", type=Path)
    series.add_argument("--count", type=int, required=True)
    series.add_argument("--interval", type=float, required=True)
    series.add_argument("--zoom", type=float)
    series.add_argument("--width", type=int)

    record = commands.add_parser("record", help="record and download")
    record.add_argument("file", type=Path)
    record.add_argument("--seconds", type=int, required=True)

    record_start = commands.add_parser("record-start", help="start")
    record_start.add_argument("--max-seconds", type=int)

    commands.add_parser("record-stop", help="stop the recording")
    commands.add_parser("status", help="show the recording state")
    commands.add_parser("list", help="list the server's recordings")

    fetch = commands.add_parser("fetch", help="download a recording")
    fetch.add_argument("name")
    fetch.add_argument("file", type=Path)

    sheet = commands.add_parser(
        "sheet", help="one JPEG with frames of a recording"
    )
    sheet.add_argument("name")
    sheet.add_argument("file", type=Path)
    add_frame_options(sheet, "width of the whole sheet in pixels")

    frames = commands.add_parser("frames", help="frames of a recording")
    frames.add_argument("name")
    frames.add_argument("folder", type=Path)
    add_frame_options(frames, "largest width of each frame in pixels")

    archive = commands.add_parser("archive", help="archive a recording")
    archive.add_argument("name")
    return parser


def add_frame_options(
    command: argparse.ArgumentParser, width_help: str
) -> None:
    """Options shared by ``sheet`` and ``frames``."""
    command.add_argument("--count", type=int, default=default_frame_count)
    command.add_argument(
        "--mode", choices=("uniform", "change"), default="uniform"
    )
    command.add_argument("--start", type=float, help="first second")
    command.add_argument("--end", type=float, help="last second")
    command.add_argument("--width", type=int, help=width_help)
    command.add_argument("--zoom", type=float, help="centre zoom, 1 to 4")
    command.add_argument(
        "--region",
        help="part of the picture as left,top,width,height fractions,"
        " such as 0.4,0.5,0.2,0.3",
    )


handlers: dict[str, Callable[[Client, argparse.Namespace], None]] = {
    "health": command_health,
    "snap": command_snap,
    "series": command_series,
    "record": command_record,
    "record-start": command_record_start,
    "record-stop": command_record_stop,
    "status": command_status,
    "list": command_list,
    "fetch": command_fetch,
    "sheet": command_sheet,
    "frames": command_frames,
    "archive": command_archive,
}


def main(argv: list[str]) -> int:
    """Run one command and return its exit code."""
    try:
        arguments = build_parser().parse_args(argv)
        url = arguments.url or os.environ.get("CAM_URL", "")
        token = os.environ.get("CAM_TOKEN", "")
        if not url:
            raise CamError(exit_usage_error, "CAM_URL is not set")
        if not token:
            raise CamError(exit_auth_failed, "CAM_TOKEN is not set")
        handlers[arguments.command](Client(url, token), arguments)
    except CamError as error:
        print(f"cam.py: {error.message}", file=sys.stderr)
        return error.exit_code
    return exit_success


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
