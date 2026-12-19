# Strategy 2: "ASSALTANDO A IQ1" (technical report)

Status: **six signal families implemented as pure functions, not registered.** Code: `backend/app/strategies/strategy_2.py`, tests: `backend/tests/test_strategy_2.py` (10 hand-checked cases, one per condition). The source has seven signal families in its plotting code, and the histogram family is the one on by default. The source's averages and price-source lists were not supplied, so the caller must supply the moving-average series. The slot is not registered until the three decisions at the end are made.

Family mapping: the source's `Call`/`Put` (Engulfing), `Call1`/`Put1` (Double engulfing), `Call2`/`Put2` (Outside bar), `Call3`/`Put3` (MACD cross), `Call4`/`Put4` (MACD zero cross), and `Call5`/`Put5` (Histogram cross) are the six families. The source's ` Call` and `Put` labels map to BUY and SELL.

Note from the fixtures: a single upward MACD move fires the MACD cross, the zero cross and the histogram cross on the same bar. Any combination rule must decide how to count those.

## Source facts

| Item | Finding |
|---|---|
| Language | Lua-style syntax with a plotting DSL (`input`, `input_group`, `security`, `plot`, `plot_shape`, `fill`). Platform and version are not stated. Not Pine Script. |
| Indicators | Moving averages: fast (period 2), slow (period 8), trend (period 200), and a signal line (period 6) over MACD = fast − slow. A histogram = MACD − signal. |
| Averages | Chosen by index into `averages[...]`. The list is not supplied, so the averages are unknown. Defaults are index 2 for all three. |
| Price source | Chosen by index into `inputs[...]`. The list is not supplied. Default index is 1. |
| Filter timeframe | `security(current_ticker_id, ...)` on a second resolution (default 5 minutes). Used only by the engulfing families. |
| Check resolution | `sec = security(...)` (default 1 minute). Used only as a guard: `if sec ~= nil`. |

## Signal families

Each family plots an arrow. "Call" maps to BUY and "Put" maps to SELL.

| Family | BUY condition (summary) | Default visibility |
|---|---|---|
| Engulfing (Call/Put) | Bullish or bearish engulfing on the current and previous bar, with price above or below both MAs in order (fast > slow > trend) | off |
| Double engulfing (Call1/Put1) | Current-bar engulfing **and** an engulfing on the filter timeframe | off |
| Outside bar (Call2/Put2) | Three-bar pattern on the current bar | off |
| MACD cross (Call3/Put3) | MACD crosses its signal, price above fast MA, fast MA above trend | off |
| MACD zero cross (Call4/Put4) | MACD crosses zero | off |
| Histogram cross (Call5/Put5) | Histogram crosses zero | **on** |

## Review points

1. **Multiple directions, one slot.** Seven families can fire on the same bar with opposite directions. The contract needs one direction per strategy. A rule for combining them is required.
2. **Default visibility.** Only the histogram family is on by default. Visibility is a user setting, so this is not a rule by itself. It is a likely intended default.
3. **Bug: signal average.** `avgSignal = averages[Signal_period]` indexes the averages list with the signal period (6), not with an average choice. The intended average is unclear, and index 6 may not exist in the list.
4. **Repainting.** The families read `close`, `open`, `high` and `low` of the current bar. On a live forming candle they change until the close. Decisions must use closed candles only.
5. **Higher-timeframe engulfing.** Family 1 combines the current bar with a `security()` bar on the filter timeframe. That bar may still be forming, so the same repainting risk applies.
6. **Look-ahead.** The filter and check `security()` calls may return forming bars. The source does not say which.
7. **Missing data.** The guard `if sec ~= nil` blocks all families when the check resolution is unavailable. No fallback is defined.
8. **Commented-out code.** Several filters and the histogram colouring are commented out, so their effect is not part of the rule.
9. **Outside-bar family.** It uses the current bar and two earlier bars, and it does not use the filter timeframe despite the commented-out check.

## Decisions needed before implementation

1. **Averages and inputs.** Owner decision: use the source defaults. Periods are 2, 8, 6 and 200 (fast, slow, signal, trend). Every average selection is index 2. The name behind index 2 is still unknown because `averages.titles` was not supplied, so the moving averages cannot be computed yet. Pending: the `averages.titles` and `inputs.titles` lists from the IQ Option script, or the owner naming the average at index 2. The defaults are recorded in `SOURCE_DEFAULTS` in `backend/app/strategies/strategy_2.py`.
2. **Signal average.** Should the signal line use the same average as the fast MA, or another one? The source's index is clearly wrong.
3. **Which families count?** Only the histogram cross, as the default setting suggests? Or all families, with conflicts handled a particular way?
4. **Conflicts.** When families disagree on the same bar, should the result be NEUTRAL?
