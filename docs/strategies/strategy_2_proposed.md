# Strategy 2: PROPOSED averages (not the owner's source)

Status: the owner's source indexes an averages list that was never supplied, so Strategy 2 stays
BLOCKED in `app/strategies/strategy_2.py`. This document describes a **proposal** that the owner
approved for evaluation. It is not the source's rule.

## What is proposed

- Periods: the source's own default inputs (`SOURCE_DEFAULTS`): fast 2, slow 8, signal 6, trend 200.
- Average type: exponential (`app.strategies.indicators.ema`) for all four averages. Chosen because
  the source's MACD families are defined on MACD, which is built from exponential averages.
- Family conditions: unchanged from `strategy_2.py`. Only the averages are proposed.

## Where it appears

- Module: `app/strategies/strategy_2_proposed.py`, evaluated as `strategy_2_proposed.<family>`.
- Every output marks it: `family_is_proposed` in the signal, `strategies_proposed` in the file.
- Selection is training-period only, like every other family. It is not admitted by default.

## Known limits

- Warm-up: the trend average needs 200 closed bars, so the first 199 bars of each run are skipped.
- Holm admission applies across all families, including this one. More families means a stricter
  threshold; a proposed family must earn admission on training data like any other.
