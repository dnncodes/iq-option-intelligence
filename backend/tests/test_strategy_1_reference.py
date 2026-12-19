"""Cross-check Strategy 1 against a naive reference written straight from the definitions.

The production code uses rolling windows. The reference below computes each value with explicit
index arithmetic on the full prefix, so an off-by-one in the rolling code shows up as a mismatch.
Random walks are used so that ties (which would make the answer depend on float rounding) are
practically impossible.
"""

import random

from app.contracts.models import Direction
from app.strategies.strategy_1 import MIN_CANDLES, crossover_direction

SLOW = 34
SIGNAL = 5


def reference_direction(closes: list[float]) -> Direction:
    n = len(closes)
    if n < MIN_CANDLES:
        return Direction.UNAVAILABLE
    # slow SMA(34) at index t needs closes[t-33 .. t]
    diff: dict[int, float] = {}
    for t in range(SLOW - 1, n):
        slow = sum(closes[t - (SLOW - 1): t + 1]) / SLOW
        diff[t] = closes[t] - slow  # fast SMA(1) is the close itself
    # WMA(5) of diff at index t needs diff[t-4 .. t], weights 1..5 with newest 5
    sig: dict[int, float] = {}
    for t in range(SLOW - 1 + SIGNAL - 1, n):
        total = 0.0
        for k in range(SIGNAL):
            total += (k + 1) * diff[t - (SIGNAL - 1) + k]
        sig[t] = total / (SIGNAL * (SIGNAL + 1) / 2)
    last, prev = n - 1, n - 2
    if diff[last] > sig[last] and diff[prev] < sig[prev]:
        return Direction.BUY
    if diff[last] < sig[last] and diff[prev] > sig[prev]:
        return Direction.SELL
    return Direction.NEUTRAL


def test_reference_agrees_with_production_on_random_walks():
    rng = random.Random(20261218)  # noqa: S311 - seeded test data, not a security use
    compared = 0
    for _ in range(40):
        price = 1.07
        closes: list[float] = []
        for _ in range(260):
            price += rng.gauss(0, 0.0004)
            closes.append(round(price, 6))
        # every prefix from the minimum length to the full series
        for end in range(MIN_CANDLES, len(closes) + 1):
            window = closes[:end]
            assert crossover_direction(window) is reference_direction(window), end
            compared += 1
    assert compared > 8000


def test_reference_agrees_on_structured_series():
    # steps, ramps and reversals exercise both crossover directions many times
    series = []
    for block in range(12):
        level = 1.0 + 0.01 * (block % 4)
        slope = 0.0005 if block % 2 == 0 else -0.0005
        for i in range(30):
            series.append(round(level + slope * i, 6))
    for end in range(MIN_CANDLES, len(series) + 1):
        window = series[:end]
        assert crossover_direction(window) is reference_direction(window), end
