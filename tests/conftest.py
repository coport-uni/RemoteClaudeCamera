"""Fixtures shared by the unit and integration suites."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest


@pytest.fixture
def restore_root_logger() -> Iterator[None]:
    """Undo ``configure_logging`` after a test that calls it.

    ``basicConfig(force=True)`` closes the handlers it replaces, so
    pytest's handlers are taken off first and put back afterwards. A
    handler left behind on a closed stream makes camera threads of later
    tests print "Logging error" tracebacks.
    """
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    root.handlers[:] = []
    yield
    for handler in root.handlers:
        handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)
