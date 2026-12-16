"""Run the wincam server: ``python -m wincam``.

Reads ``CAM_`` settings from the environment and ``.env``. Exits with a
one-line message and code 1 when ``CAM_AUTH_TOKEN`` is missing or weak.
"""

from __future__ import annotations

import logging
import sys

import uvicorn

from wincam.app import create_app
from wincam.camera import Camera
from wincam.config import Settings
from wincam.security import InvalidTokenError

exit_config_error = 1
log_format = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def main() -> int:
    """Start the server and block until it stops."""
    settings = Settings()
    logging.basicConfig(level=settings.log_level.upper(), format=log_format)
    camera = Camera.from_settings(settings)
    try:
        app = create_app(camera, settings)
    except InvalidTokenError as error:
        print(f"error: {error}", file=sys.stderr)
        return exit_config_error
    logging.getLogger(__name__).info(
        "listening on http://%s:%d", settings.host, settings.port
    )
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
