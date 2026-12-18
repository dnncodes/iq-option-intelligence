from datetime import UTC, datetime, timedelta

from app.contracts.models import Candle, Direction, MarketCategory
from app.market.catalogue import EUR_USD
from app.strategies.registry import StrategyRegistry
from app.strategies.strategy_1 import MIN_CANDLES, Strategy1Template

T = (1797609000 // 900) * 900  # aligned to M15


def _candles(closes):
    out = []
    for i, c in enumerate(closes):
        start = datetime.fromtimestamp(T + i * 60, tz=UTC)
        out.append(Candle(
            instrument_id=EUR_USD.active_id, timeframe="M1", open_time=start,
            close_time=start + timedelta(minutes=1), open=c, high=c + 0.0001,
            low=c - 0.0001, close=c, volume=None, is_complete=True, source="test",
        ))
    return out


def _now(n):
    return datetime.fromtimestamp(T + n * 60, tz=UTC)


def test_template_returns_buy_from_close_prices():
    closes = [10.0] * 40 + [20.0] * 10 + [40.0]
    candles = _candles(closes)
    t = Strategy1Template(lambda iid, tf: candles)
    r = t.evaluate(EUR_USD.active_id, "M1", _now(len(closes)))
    assert r.strategy_id == "strategy_1"
    assert r.direction is Direction.BUY
    assert r.validity is True
    assert r.strategy_score is None  # no invented score


def test_incomplete_candles_are_excluded():
    closes = [10.0] * 40 + [20.0] * 10 + [40.0]
    candles = _candles(closes)
    last = candles[-1]
    forming = last.model_copy(update={"is_complete": False, "close": 99.0, "high": 99.0005})
    candles[-1] = forming
    t = Strategy1Template(lambda iid, tf: candles)
    r = t.evaluate(EUR_USD.active_id, "M1", _now(len(closes)))
    assert r.direction is not Direction.BUY  # forming bar is not used


def test_short_history_is_unavailable_and_invalid():
    candles = _candles([10.0] * (MIN_CANDLES - 1))
    t = Strategy1Template(lambda iid, tf: candles)
    r = t.evaluate(EUR_USD.active_id, "M1", _now(MIN_CANDLES))
    assert r.direction is Direction.UNAVAILABLE
    assert r.validity is False
    assert r.rejection_reasons


def test_loads_into_slot_one_and_reports_in_matrix():
    closes = [10.0] * 40 + [20.0] * 10 + [40.0]
    candles = _candles(closes)
    reg = StrategyRegistry()
    reg.load("strategy_1", Strategy1Template(lambda iid, tf: candles))
    results = reg.evaluate_all(EUR_USD.active_id, MarketCategory.SPOT, "M1", _now(len(closes)))
    by_id = {r.strategy_id: r for r in results}
    assert by_id["strategy_1"].direction is Direction.BUY
    assert by_id["strategy_2"].direction is Direction.UNAVAILABLE
    assert reg.status()[0]["name"] == "Moving-average crossover (EvertonScript)"
