# Default quality inputs for all strategies

Code: `backend/app/evaluation/defaults.py`. Tests: `backend/tests/test_defaults.py`.

These defaults govern how every strategy's signals are labelled, scored and gated. They are short-expiry settings and statistical gates. They are not trading rules, and they do not claim any accuracy.

## Quality defaults (apply to all strategies)

| Input | Default | Why |
|---|---|---|
| Expiries tested | 2, 3, 5 minutes (120, 180, 300 s) | Short-trade horizons. Same set as before, now in one place. |
| Score expiry (parameter search, headline) | 3 minutes (180 s) | Unchanged from the existing search. The data show no edge at 2, 3 or 5 minutes, so this is a convention, not a finding. |
| Minimum decided trades | 200 | Below this a rate is reported as insufficient, never as a number. Matches the dashboard. |
| Confidence interval | Wilson, 95% (z = 1.96) | Lower bound is used for selection. |
| Train / test split | 50% / 50%, by time | Test period is read once, after the choice. |
| Embargo | 6 minutes (longest expiry + 1 candle) | No test trade is open across the split. |
| Contiguous candles | Required | A gap blocks the decision. Gaps are never filled. |
| Broker payout ratio | **None** | Not verified (`docs/provider-verification.md`). Breakeven cannot be computed, so none is quoted. |

## Source defaults (per strategy)

Copied from each script's own `input()` calls. Not tuned. Average and price selections are 1-based indices into lists that were not supplied, so only the indices are recorded.

| Slot | Script | Numeric defaults |
|---|---|---|
| strategy_1 | @EvertonScript | fast 1, slow 34, signal 5 (close-based, see `strategy_1.md`) |
| strategy_2 | ASSALTANDO A IQ1 | periods fast 2, slow 8, signal 6, trend 200; average index 2; filter 5m, check 1m |
| strategy_3 | King | SMA 21, EMA 5 |
| strategy_4 | Setup CIRCULO Pro | channel 10; EMAs 10, 100 (price), 3, 13 (hlc3) |
| strategy_5 | Trader Price 2024 | count lookback 4 (`close[4]`), setup count 9 |
| strategy_6 | IQSignal | none (colours only) |
| strategy_7 | Double Engulfing | periods fast 12, slow 26, trend 100; average index 2; filter 5m, check 1m |

Drift guards in `test_defaults.py` check every value above against its source file, so a changed source fails the test.

## Status

- Defaults are recorded for all seven slots. Only strategy 1 has a template, and only the source values above are used.
- No strategy is registered for scoring beyond strategy 1. Strategies 2–7 still need the decisions in their reports (`docs/strategies/strategy_N.md`).
- Changing a quality default needs an owner decision and a new entry here. It must not be changed to improve a result.
