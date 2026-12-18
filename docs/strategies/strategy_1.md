# Strategy 1: "FIBO REI DAS BINARIAS" (technical report)

Status: **not yet translated.** The supplied source produces Fibonacci price levels, not a BUY or SELL direction. A direction rule is required before it can enter the registry.

## Source facts

| Item | Finding |
|---|---|
| Language | Lua-style syntax with a plotting DSL (`input`, `input_group`, `security`, `plot`, `na_mode`). The platform and version are not stated. It is not Pine Script (no `//@version` header). |
| Indicators | None standard. Fibonacci levels of the candle range: midpoint M0 = (high + low) / 2, and levels at 0.236, 0.53 and 0.618. |
| Parameters | `method_id` = 1 (only "Fibonacci"). Colours and line widths for groups M0, Mx, Mn and Tx. |
| BUY conditions | **None in the source.** |
| SELL conditions | **None in the source.** |
| Confirmation conditions | None. |
| Filters | None. |
| Data source | `security(current_ticker_id, resolution)`. The resolution depends on the chart: daily chart uses `1M`, weekly or monthly chart uses `1Y`, and every other chart uses `1D`. |

## Required review points

1. **Direction logic:** absent. The contract needs BUY, SELL, NEUTRAL or UNAVAILABLE, and this source gives none of them.
2. **Repainting risk: high.** The levels come from `security()` on a higher timeframe. If that call returns the still-forming daily candle, the levels move until the day closes. The source does not say which bar is returned.
3. **Look-ahead bias:** possible for the same reason. Confirm whether `security()` returns only closed bars.
4. **Timeframe mismatch:** every intraday chart (M1 to H4) uses daily range levels. Binary expiries of 1 to 15 minutes therefore react to a daily structure, and the source does not say whether that is intended.
5. **Missing data:** `if sec then` guards the block. Tx1 to Tx4 are assigned only when close is not equal to open. On a doji candle they stay undefined, so those levels plot as missing.
6. **Candle-close requirement:** none. The levels are recalculated on every tick.
7. **Historical and live differences:** the same code runs in both, so repainting would also differ between history and live.
8. **Scope of `candle`:** `method (sec)` passes a series, but `fibo_points(candle)` reads `candle.low`, `candle.high` and `candle.open` as single values. Whether the platform handles this as one bar or as the whole series must be confirmed.
9. **Level 0.53:** unusual, because standard retracement levels are 0.5 and 0.618. Confirm whether 0.53 is intended.
10. **Plotting:** all four Tx levels share one label, `Tx`, which makes them hard to tell apart.
11. **Complexity:** O(1) per bar. Negligible cost.

## Open questions for the owner

- What rule turns these levels into BUY or SELL? For example, a close above or below a named level, or a touch of a level from one side.
- Should the daily-range levels drive intraday expiries, or should they use the chart's own timeframe?
- Is `security()` expected to return the last closed daily bar? That decides whether the levels repaint.
- Is 0.53 intended, or should it be 0.5?

## Next step

After the direction rule is supplied, implement it as an independent module, add fixture tests from the owner's chart, and record any difference from the original behaviour in this file.
