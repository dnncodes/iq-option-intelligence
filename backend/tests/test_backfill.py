import sqlite3

import pytest

from app.market.backfill import (
    candle_ts,
    candles_from_reply,
    in_window,
    next_cursor,
    parse_history_candles,
    store_rows,
)
from app.storage.migrations import apply_migrations

T = 1797631140


def candle(ts, o=1.0, h=1.2, lo=0.9, c=1.1, vol=5):
    return {"from": ts, "to": ts + 60, "at": ts * 1_000_000_000, "open": o, "max": h,
            "min": lo, "close": c, "volume": vol, "id": 1}


def mem_db():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    apply_migrations(conn)
    return conn


def test_valid_candles_become_rows():
    page = parse_history_candles([candle(T), candle(T + 60)], 1861, 60)
    assert page.rejected == 0
    assert page.rows[0] == (1861, 60, T, 1.0, 1.2, 0.9, 1.1, 5.0)
    assert len(page.rows) == 2


def test_ohlc_violation_is_rejected_not_stored():
    bad = candle(T, o=2.0, h=1.2)  # open above high
    page = parse_history_candles([bad, candle(T + 60)], 1861, 60)
    assert page.rejected == 1
    assert len(page.rows) == 1


def test_missing_or_non_numeric_fields_are_rejected():
    broken = {"from": T, "open": "x", "max": 1, "min": 1, "close": 1}
    page = parse_history_candles([broken], 1861, 60)
    assert page.rejected == 1 and page.rows == []


def test_non_positive_price_is_rejected():
    page = parse_history_candles([candle(T, o=0.0, lo=0.0, c=0.0, h=0.0)], 1861, 60)
    assert page.rejected == 1


def test_negative_volume_is_rejected():
    page = parse_history_candles([candle(T, vol=-1)], 1861, 60)
    assert page.rejected == 1


def test_null_volume_is_kept_as_null():
    page = parse_history_candles([candle(T, vol=None)], 1861, 60)
    assert page.rows[0][7] is None


def test_store_is_idempotent_and_never_overwrites():
    conn = mem_db()
    first = parse_history_candles([candle(T)], 1861, 60).rows
    assert store_rows(conn, first) == 1
    # Same key, different values: the stored row must be kept unchanged.
    changed = parse_history_candles([candle(T, c=1.15)], 1861, 60).rows
    assert store_rows(conn, changed) == 0
    close = conn.execute("SELECT close, source FROM candles_history WHERE from_ts = ?",
                         (T,)).fetchone()
    assert close == (1.1, "get-candles/v2")


def test_check_constraint_blocks_invalid_row_at_database_level():
    conn = mem_db()
    bad = (1861, 60, T, 2.0, 1.2, 0.9, 1.1, 5.0)  # open above high
    try:
        conn.execute("INSERT INTO candles_history (instrument_id, size, from_ts, open, high,"
                     " low, close, volume, source) VALUES (?,?,?,?,?,?,?,?,'t')", bad)
    except sqlite3.IntegrityError:
        return
    raise AssertionError("invalid OHLC was stored")


def test_infinite_price_is_rejected_not_stored():
    page = parse_history_candles([candle(T, h=float("inf"))], 1861, 60)
    assert page.rejected == 1 and page.rows == []


def test_nan_and_infinite_volume_are_rejected():
    nan_vol = parse_history_candles([candle(T, vol=float("nan"))], 1861, 60)
    inf_vol = parse_history_candles([candle(T, vol=float("inf"))], 1861, 60)
    assert nan_vol.rejected == 1 and inf_vol.rejected == 1


def test_candle_without_usable_open_time_is_rejected_and_does_not_abort_the_page():
    no_from = {"open": 1.0, "max": 1.2, "min": 0.9, "close": 1.1, "volume": 5}
    page = parse_history_candles([no_from, candle(T)], 1861, 60)
    assert page.rejected == 1 and len(page.rows) == 1


def test_boolean_or_non_finite_open_time_is_unusable():
    assert candle_ts({"from": True}) is None
    assert candle_ts({"from": float("nan")}) is None
    assert candle_ts({"from": "1797631140"}) == 1797631140


def test_next_cursor_walks_back_one_page_and_stops_at_start():
    page = [candle(T + 60), candle(T)]
    assert next_cursor(page, 60, start_ts=T - 10_000) == T - 60
    assert next_cursor(page, 60, start_ts=T) is None


def test_next_cursor_ignores_malformed_candles_and_stops_when_none_are_usable():
    malformed = {"open": 1.0}
    assert next_cursor([malformed, candle(T)], 60, start_ts=T - 10_000) == T - 60
    assert next_cursor([malformed], 60, start_ts=T - 10_000) is None


def test_in_window_drops_rows_older_than_the_requested_start():
    rows = [(1861, 60, T - 60, 1.0, 1.2, 0.9, 1.1, 5.0), (1861, 60, T, 1.0, 1.2, 0.9, 1.1, 5.0)]
    kept = in_window(rows, start_ts=T)
    assert [r[2] for r in kept] == [T]


def test_reply_for_the_request_returns_its_candles():
    raw = '{"name": "candles", "request_id": "bf1", "msg": {"candles": [{"from": 1}]}}'
    assert candles_from_reply(raw, "bf1") == [{"from": 1}]


def test_non_json_frame_is_skipped_not_fatal():
    assert candles_from_reply("not json {", "bf1") is None
    assert candles_from_reply(b"\xff\xfe", "bf1") is None


def test_reply_to_another_request_is_skipped():
    raw = '{"name": "candles", "request_id": "bf2", "msg": {"candles": []}}'
    assert candles_from_reply(raw, "bf1") is None


def test_other_message_names_are_skipped():
    assert candles_from_reply('{"name": "timeSync", "msg": 1}', "bf1") is None
    assert candles_from_reply("[1, 2, 3]", "bf1") is None


def test_malformed_body_for_the_request_is_a_protocol_error():
    raw = '{"name": "candles", "request_id": "bf1", "msg": "oops"}'
    with pytest.raises(ValueError):
        candles_from_reply(raw, "bf1")
