from datetime import UTC, datetime, timedelta

from app.contracts.models import Candle, DataQuality, Direction
from app.strategies.strategy_1 import Strategy1Template, contiguous_tail

BASE = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)


def candle(i, close=1.0):
    t = BASE + i * MINUTE
    return Candle(instrument_id=1861, timeframe="M1", open_time=t,
                  close_time=t + MINUTE, open=1.0, high=max(1.0, close) + 0.1,
                  low=min(1.0, close) - 0.1, close=close, is_complete=True, source="test")


def test_tail_stops_at_first_missing_minute():
    candles = [candle(0), candle(1), candle(3), candle(4)]  # minute 2 is missing
    tail = contiguous_tail(candles, 60)
    assert [c.open_time for c in tail] == [candles[2].open_time, candles[3].open_time]


def test_tail_of_contiguous_run_is_whole_run():
    candles = [candle(i) for i in range(5)]
    assert len(contiguous_tail(candles, 60)) == 5


def test_tail_of_empty_is_empty():
    assert contiguous_tail([], 60) == []


def test_template_is_unavailable_when_a_gap_shortens_the_window():
    # 60 candles, but a gap at minute 30 leaves only 29 contiguous minutes at the end.
    candles = [candle(i, 1.0 + 0.001 * i) for i in range(60) if i != 30]
    template = Strategy1Template(lambda _id, _tf: candles)
    now = candles[-1].close_time
    result = template.evaluate(1861, "M1", now)
    assert result.validity is False
    assert result.direction is Direction.UNAVAILABLE
    assert result.data_quality is DataQuality.INCOMPLETE
    assert "no gap" in result.rejection_reasons[0]


def test_template_uses_full_window_when_no_gap():
    candles = [candle(i, 1.0 + 0.001 * i) for i in range(60)]
    template = Strategy1Template(lambda _id, _tf: candles)
    result = template.evaluate(1861, "M1", candles[-1].close_time)
    assert result.validity is True
