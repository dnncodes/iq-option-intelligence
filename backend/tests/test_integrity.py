import sqlite3

from app.market.integrity import check

NOW = 1_800_000_000 - 1_800_000_000 % 60
DAY = 86400


def _db(rows):
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE candles_history (instrument_id INTEGER, size INTEGER, from_ts INTEGER, "
        "open REAL, high REAL, low REAL, close REAL, volume REAL, source TEXT, fetched_at TEXT)"
    )
    conn.executemany(
        "INSERT INTO candles_history VALUES (?, 60, ?, ?, ?, ?, ?, 0, 's', 'x')", rows
    )
    return conn


def _good(iid, start, minutes):
    return [(iid, start + 60 * i, 1.0, 1.2, 0.9, 1.1) for i in range(minutes)]


def test_a_clean_contiguous_asset_has_full_coverage_and_no_defects():
    out = check(_db(_good(1, NOW - 7 * DAY, 7 * 1440 + 1)), 7, NOW)
    a = out["per_asset"][0]
    assert out["assets_with_defects"] == 0
    assert a["gaps"] == 0 and a["coverage"] == 1.0 and a["covers_window"] and a["reaches_now"]


def test_a_missing_stretch_is_counted_as_one_gap_and_never_filled():
    rows = _good(1, NOW - 3600, 10) + _good(1, NOW - 3600 + 60 * 30, 10)
    a = check(_db(rows), 7, NOW)["per_asset"][0]
    assert a["gaps"] == 1 and a["max_gap_minutes"] == 21 and a["rows"] == 20
    assert a["coverage"] < 1.0


def test_bad_candles_are_flagged_per_asset():
    rows = _good(1, NOW - 600, 3)
    rows += [(2, NOW - 600, 1.0, 0.8, 0.9, 1.1)]         # high below low
    rows += [(3, NOW - 600, 0.0, 1.0, 0.0, 0.5)]         # non-positive price
    rows += [(4, NOW - 600 + 7, 1.0, 1.2, 0.9, 1.1)]     # off the minute boundary
    out = check(_db(rows), 7, NOW)
    assert sorted(out["defects"]) == [2, 3, 4]
    by_id = {a["instrument_id"]: a for a in out["per_asset"]}
    assert by_id[2]["bad_ohlc"] == 1 and by_id[3]["bad_price"] == 1 and by_id[4]["misaligned"] == 1


def test_candles_older_than_the_window_are_ignored():
    out = check(_db(_good(1, NOW - 30 * DAY, 100)), 7, NOW)
    assert out["assets"] == 0 and out["median_coverage"] is None
