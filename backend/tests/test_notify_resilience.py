"""The notifier loop must survive one bad pass: a single error never stops posting."""

from __future__ import annotations

import pytest

from app.notify.service import run_forever


class _Flaky:
    def __init__(self, failures: list[BaseException]) -> None:
        self.calls = 0
        self._failures = failures

    def step(self) -> list[str]:
        self.calls += 1
        if self.calls <= len(self._failures):
            raise self._failures[self.calls - 1]
        if self.calls == 4:
            raise KeyboardInterrupt  # stop the endless loop for the test
        return []


def test_an_unexpected_error_is_logged_and_the_loop_carries_on():
    notifier = _Flaky([ValueError("bad row")])
    with pytest.raises(KeyboardInterrupt):
        run_forever(notifier, 0, sleep=lambda _s: None)
    assert notifier.calls == 4


def test_a_database_error_still_does_not_stop_the_loop():
    import sqlite3

    notifier = _Flaky([sqlite3.OperationalError("database is locked")])
    with pytest.raises(KeyboardInterrupt):
        run_forever(notifier, 0, sleep=lambda _s: None)
    assert notifier.calls == 4
