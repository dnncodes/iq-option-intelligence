from datetime import UTC, datetime

from app.contracts.models import DataQuality, Direction, MarketCategory, StrategyResult
from app.strategies.registry import STRATEGY_IDS, StrategyRegistry

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


class _Stub:
    def __init__(self, sid, name="Stub", version="1.0.0", direction=Direction.BUY, raise_error=False):
        self.sid, self.name, self.version = sid, name, version
        self.direction, self.raise_error = direction, raise_error

    def evaluate(self, instrument_id, timeframe, now):
        if self.raise_error:
            raise RuntimeError("boom")
        return StrategyResult(
            strategy_id=self.sid, strategy_name=self.name, strategy_version=self.version,
            instrument_id=instrument_id, market_category=MarketCategory.SPOT, timeframe=timeframe,
            candle_timestamp=now, calculation_timestamp=now, direction=self.direction,
            signal_state="ACTIVE", confirmation_status="CONFIRMED", validity=True,
            data_quality=DataQuality.HEALTHY,
        )


def _eval(reg, **kw):
    return reg.evaluate_all(1861, MarketCategory.SPOT, "M1", NOW, **kw)


def test_seven_slots_exist_and_are_named_only_by_id():
    assert STRATEGY_IDS == tuple(f"strategy_{i}" for i in range(1, 8))
    assert [s["strategy_id"] for s in StrategyRegistry().status()] == list(STRATEGY_IDS)


def test_empty_slots_are_unavailable_not_neutral():
    results = _eval(StrategyRegistry())
    assert len(results) == 7
    assert all(r.direction is Direction.UNAVAILABLE for r in results)
    assert all(r.validity is False for r in results)


def test_loaded_template_is_used_and_others_stay_unavailable():
    reg = StrategyRegistry()
    reg.load("strategy_3", _Stub("strategy_3"))
    by_id = {r.strategy_id: r for r in _eval(reg)}
    assert by_id["strategy_3"].direction is Direction.BUY
    assert by_id["strategy_1"].direction is Direction.UNAVAILABLE


def test_disabled_slot_is_unavailable():
    reg = StrategyRegistry()
    reg.load("strategy_2", _Stub("strategy_2"))
    reg.set_enabled("strategy_2", False)
    by_id = {r.strategy_id: r for r in _eval(reg)}
    assert by_id["strategy_2"].direction is Direction.UNAVAILABLE


def test_failing_template_is_isolated_and_reported():
    reg = StrategyRegistry()
    reg.load("strategy_4", _Stub("strategy_4", raise_error=True))
    reg.load("strategy_5", _Stub("strategy_5"))
    errors = []
    by_id = {r.strategy_id: r for r in _eval(reg, on_error=lambda sid, e: errors.append(sid))}
    assert errors == ["strategy_4"]
    assert by_id["strategy_4"].direction is Direction.UNAVAILABLE
    assert by_id["strategy_5"].direction is Direction.BUY


def test_mismatched_strategy_id_is_rejected():
    reg = StrategyRegistry()
    reg.load("strategy_6", _Stub("strategy_1"))
    by_id = {r.strategy_id: r for r in _eval(reg)}
    assert by_id["strategy_6"].direction is Direction.UNAVAILABLE


def test_template_needs_name_and_version():
    reg = StrategyRegistry()
    bad = _Stub("strategy_1", name="", version="")
    try:
        reg.load("strategy_1", bad)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_unknown_strategy_id_raises():
    try:
        StrategyRegistry().slot("strategy_9")
    except KeyError:
        return
    raise AssertionError("expected KeyError")
