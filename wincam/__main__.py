"""Run the wincam server: ``python -m wincam``.

Reads ``CAM_`` settings from the environment and ``.env``. Exits with a
one-line message and code 1 when ``CAM_AUTH_TOKEN`` is missing or weak,
or when ``CAM_HOST`` cannot be used.

The server also runs unattended from the Task Scheduler with
``pythonw.exe`` (stage 8), where there is no console: everything is
logged to ``logs/wincam.log`` as well.
"""

from __future__ import annotations

import errno
import logging
import socket
import sys
import time
from collections.abc import Callable

import uvicorn

from wincam.app import create_app
from wincam.camera import Camera
from wincam.config import Settings
from wincam.logs import configure_logging
from wincam.security import InvalidTokenError

logger = logging.getLogger(__name__)

exit_config_error = 1
bind_retry_seconds = 5.0
# Windows reports a missing local address as WSAEADDRNOTAVAIL.
windows_address_not_available = 10049


class AddressWaitTimeoutError(Exception):
    """``CAM_HOST`` did not become available in time."""


def try_bind(host: str, port: int) -> None:
    """Bind and release a socket, to see whether the address exists.

    Raises:
        OSError: As raised by ``bind``.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((host, port))
    finally:
        probe.close()


def is_address_missing(error: OSError) -> bool:
    """Whether a bind error means the address is not (yet) on this host."""
    winerror = getattr(error, "winerror", None)
    return (
        error.errno == errno.EADDRNOTAVAIL
        or winerror == windows_address_not_available
    )


def wait_for_address(
    host: str,
    port: int,
    timeout_seconds: float,
    bind: Callable[[str, int], None] = try_bind,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> float:
    """Wait until ``host`` is an address of this machine.

    At logon the server can start before the Wi-Fi has its address.
    Other bind errors, such as the port already in use, are not waited
    for.

    Returns:
        Seconds waited.

    Raises:
        AddressWaitTimeoutError: If the address is still missing after
            ``timeout_seconds``.
        OSError: For any other bind error.
    """
    started = clock()
    while True:
        try:
            bind(host, port)
            return clock() - started
        except OSError as error:
            if not is_address_missing(error):
                raise
            waited = clock() - started
            if waited >= timeout_seconds:
                raise AddressWaitTimeoutError(
                    f"{host} is not an address of this machine after"
                    f" {waited:.0f} s"
                ) from error
            logger.info("waiting for %s (%s)", host, error)
            sleep(bind_retry_seconds)


def main() -> int:
    """Start the server and block until it stops."""
    settings = Settings()
    log_file = configure_logging(
        settings.log_level, settings.log_dir, settings.log_max_mb
    )
    logger.info("starting, log file %s", log_file.baseFilename)
    camera = Camera.from_settings(settings)
    try:
        app = create_app(camera, settings)
        waited = wait_for_address(
            settings.host, settings.port, settings.bind_wait_seconds
        )
    except (InvalidTokenError, OSError, AddressWaitTimeoutError) as error:
        logger.error("cannot start: %s", error)
        if sys.stderr is not None:
            print(f"error: {error}", file=sys.stderr)
        return exit_config_error
    if waited > 0:
        logger.info("%s became available after %.1f s", settings.host, waited)
    logger.info("listening on http://%s:%d", settings.host, settings.port)
    # log_config=None keeps uvicorn's loggers on the handlers set above,
    # so its messages reach the log file too.
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        log_config=None,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
