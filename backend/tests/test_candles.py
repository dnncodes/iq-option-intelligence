from datetime import UTC, datetime

import pytest

from app.contracts.models import Candle
from app.market.candles import SecondBarStore, aggregate, parse_candle_frame
from app.market.catalogue import EUR_USD, KNOWN

# Epoch second aligned to an M15 boundary, so M1, M5 and M15 buckets all start cleanly.
T = (1797609000 // 900) * 900
assert T % 900 == 0


def frame(second, o=1.06745, h=1.06748, lo=1.06740, c=1.06745, volume=None):
    msg = {
        "active_id": 1861, "size": 1, "at": second * 1000, "from": second, "to": second + 1,
        "open": o, "close": c, "min": lo, "max": h, "phase": "closed",
    }
    if volume is not None:
        msg["volume"] = volume
    return msg


def bar(second, **kw):
    return parse_candle_frame(frame(second, **kw))


def test_catalogue_maps_eur_usd_to_1861():
    assert EUR_USD.active_id == 1861
    assert KNOWN[1861].canonical_symbol == "EURUSD"
    assert 1 not in KNOWN


def test_parse_rejects_non_one_second_frames():
    msg = frame(T)
    msg["size"] = 60
    with pytest.raises(ValueError):
        parse_candle_frame(msg)


def test_parse_rejects_ohlc_violation():
    with pytest.raises(ValueError):
        parse_candle_frame(frame(T, h=1.0670))  # high below open/close


def test_parse_rejects_missing_fields():
    msg = frame(T)
    del msg["max"]
    with pytest.raises(ValueError):
        parse_candle_frame(msg)


def test_duplicate_second_overwrites_and_is_counted():
    store = SecondBarStore(max_seconds=120)
    store.add(bar(T, c=1.06745))
    store.add(bar(T, c=1.06760, h=1.06762))
    assert len(store) == 1
    assert store.get(T).close == 1.06760
    assert store.duplicates_overwritten == 1


def test_store_is_bounded():
    store = SecondBarStore(max_seconds=60)
    for i in range(100):
        store.add(bar(T + i))
    assert len(store) == 60
    assert store.get(T) is None  # oldest evicted
    assert store.get(T + 99) is not None


def test_minute_candle_from_full_minute():
    store = SecondBarStore(max_seconds=300)
    for i in range(60):
        store.add(bar(T + i, o=1.1, h=1.2, lo=1.0, c=1.1, volume=2))
    candles = aggregate(store, 1861, "M1", now_second=T + 61)
    assert len(candles) == 1
    c = candles[0]
    assert c.is_complete is True
    assert c.open_time == datetime.fromtimestamp(T, tz=UTC)
    assert (c.close_time - c.open_time).total_seconds() == 60
    assert c.volume == 120


def test_gap_marks_candle_incomplete_and_is_not_filled():
    store = SecondBarStore(max_seconds=300)
    for i in range(60):
        if i in (10, 11, 12):  # three missing seconds
            continue
        store.add(bar(T + i, o=1.1, h=1.2, lo=1.0, c=1.1))
    candles = aggregate(store, 1861, "M1", now_second=T + 61)
    assert len(candles) == 1
    assert candles[0].is_complete is False


def test_still_forming_bucket_is_not_returned():
    store = SecondBarStore(max_seconds=300)
    for i in range(30):
        store.add(bar(T + i))
    # Bucket [T, T+60) has not closed at T+30.
    assert aggregate(store, 1861, "M1", now_second=T + 30) == []


def test_aggregation_uses_first_open_last_close_and_extremes():
    store = SecondBarStore(max_seconds=300)
    store.add(bar(T, o=1.10, h=1.11, lo=1.09, c=1.105))
    store.add(bar(T + 1, o=1.105, h=1.30, lo=1.104, c=1.12))
    store.add(bar(T + 2, o=1.12, h=1.13, lo=1.05, c=1.06))
    for i in range(3, 60):
        store.add(bar(T + i, o=1.06, h=1.061, lo=1.059, c=1.06))
    c = aggregate(store, 1861, "M1", now_second=T + 61)[0]
    assert c.open == 1.10
    assert c.close == 1.06
    assert c.high == 1.30
    assert c.low == 1.05


def test_volume_is_none_when_any_second_lacks_it():
    store = SecondBarStore(max_seconds=300)
    store.add(bar(T, volume=5))
    store.add(bar(T + 1))  # no volume
    for i in range(2, 60):
        store.add(bar(T + i, volume=1))
    c = aggregate(store, 1861, "M1", now_second=T + 61)[0]
    assert c.volume is None


def test_m5_aggregation_yields_one_candle_per_bucket():
    store = SecondBarStore(max_seconds=600)
    for i in range(300):
        store.add(bar(T + i))
    candles = aggregate(store, 1861, "M5", now_second=T + 301)
    assert len(candles) == 1
    assert all(isinstance(x, Candle) for x in candles)
