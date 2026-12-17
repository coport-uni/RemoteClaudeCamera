"""Waiting for ``CAM_HOST`` at startup."""

from __future__ import annotations

import errno

import pytest

from tests.fakes import FakeClock
from wincam.__main__ import (
    AddressWaitTimeoutError,
    bind_retry_seconds,
    is_address_missing,
    wait_for_address,
    windows_address_not_available,
)

host = "192.168.1.50"
port = 8579
missing_tries = 3
timeout_seconds = 60.0


class FakeWindowsError(OSError):
    """An OSError carrying a Windows error code, on any platform."""

    def __init__(self, code: int) -> None:
        super().__init__(0, "windows error")
        self.winerror = code


class FlakyBind:
    """Fails ``failures`` times with ``error``, then binds."""

    def __init__(self, failures: int, error: OSError) -> None:
        self.failures = failures
        self.error = error
        self.calls = 0

    def __call__(self, _host: str, _port: int) -> None:
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error


def missing() -> OSError:
    return OSError(errno.EADDRNOTAVAIL, "cannot assign requested address")


def test_address_missing_errors() -> None:
    assert is_address_missing(missing())
    assert is_address_missing(FakeWindowsError(windows_address_not_available))
    assert not is_address_missing(OSError(errno.EADDRINUSE, "in use"))


def test_waits_until_the_address_appears() -> None:
    clock = FakeClock(start=0.0)
    bind = FlakyBind(missing_tries, missing())
    waited = wait_for_address(
        host, port, timeout_seconds, bind, clock.advance, clock
    )
    assert bind.calls == missing_tries + 1
    assert waited == pytest.approx(missing_tries * bind_retry_seconds)


def test_gives_up_after_the_timeout() -> None:
    clock = FakeClock(start=0.0)
    never = FlakyBind(10**6, missing())
    with pytest.raises(AddressWaitTimeoutError):
        wait_for_address(
            host, port, timeout_seconds, never, clock.advance, clock
        )
    assert clock() >= timeout_seconds


def test_other_errors_are_not_waited_for() -> None:
    clock = FakeClock(start=0.0)
    in_use = FlakyBind(1, OSError(errno.EADDRINUSE, "in use"))
    with pytest.raises(OSError):
        wait_for_address(
            host, port, timeout_seconds, in_use, clock.advance, clock
        )
    assert in_use.calls == 1
    assert clock() == 0.0


def test_no_wait_when_the_address_exists() -> None:
    clock = FakeClock(start=0.0)
    bind = FlakyBind(0, missing())
    assert wait_for_address(host, port, 0.0, bind, clock.advance, clock) == 0.0
