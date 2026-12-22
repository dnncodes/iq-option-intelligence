"""The daily anchor is rebuilt once per UTC day, not on every dashboard request."""

from __future__ import annotations

from app import dashboard as dash

DAY1 = 1797609000 // 86_400 * 86_400  # the start of a UTC day
DAY_SECONDS = 86_400


def test_the_daily_anchor_is_built_once_per_utc_day(monkeypatch):
    dash._DAILY_CACHE.clear()
    calls = []

    def fake_bars(_conn, _active, start):
        calls.append(start)
        return []

    monkeypatch.setattr(dash, "_last_second", lambda _c, _a: DAY1 + 3600)
    monkeypatch.setattr(dash, "_bars_since", fake_bars)
    for _ in range(5):
        dash._daily_candles(None, 1861)
    assert len(calls) == 1  # four requests came from the cache


def test_the_cache_rolls_over_at_utc_midnight(monkeypatch):
    dash._DAILY_CACHE.clear()
    calls = []
    now = {"second": DAY1 + 3600}
    monkeypatch.setattr(dash, "_last_second", lambda _c, _a: now["second"])
    monkeypatch.setattr(dash, "_bars_since", lambda *_a: calls.append(1) or [])
    dash._daily_candles(None, 1861)
    now["second"] = DAY1 + DAY_SECONDS + 5  # the next UTC day
    dash._daily_candles(None, 1861)
    assert len(calls) == 2


def test_the_cache_is_kept_per_asset(monkeypatch):
    dash._DAILY_CACHE.clear()
    calls = []
    monkeypatch.setattr(dash, "_last_second", lambda _c, _a: DAY1 + 60)
    monkeypatch.setattr(dash, "_bars_since", lambda _c, a, _s: calls.append(a) or [])
    dash._daily_candles(None, 1861)
    dash._daily_candles(None, 1862)
    dash._daily_candles(None, 1861)
    assert calls == [1861, 1862]
