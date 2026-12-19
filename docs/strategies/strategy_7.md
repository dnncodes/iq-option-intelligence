# Strategy 7: "Double Engulfing" (technical report)

Status: **not implemented.** The source is in `docs/strategies/source/strategy_7_double_engulfing.txt`.
Implementation waits for the decisions listed at the end. This report replaces an earlier report
that described a different script ("SCRIPT GAP TRADER"); the owner confirmed slot 7 is Double Engulfing.

## Source facts

| Item | Finding |
|---|---|
| Language | Same IQ Option plotting DSL as Strategy 2 (`input`, `input_group`, `security`, `plot_shape`, `fill`). |
| Moving averages | Fast 12, slow 26, trend 100. Each has an average choice and a price-source choice, indexed into `averages[...]` and `inputs[...]`. The lists are not supplied, so the averages and price sources are unknown. |
| Candle check resolution | `sec = security(current_ticker_id, candle_time[6])`, which is 1 minute by default. Used only as a guard: `if (sec ~= nil)`. |
| Filter timeframe | `filter_pa = security(current_ticker_id, filter_source[8])`, which is 5 minutes by default. Used only by the double-engulfing families. |
| Area fill | Between the fast and slow averages. Visible by default. Drawn only; not a signal. |

## Signal families

Each family plots an arrow. "Call" maps to BUY and "Put" maps to SELL.

| Family | Default visibility | BUY condition (summary) | SELL condition (summary) |
|---|---|---|---|
| Engulfing (Call / Put) | off | Bullish engulfing on the current bar and the previous bar, with the body larger than the previous body, and price above fast MA, fast above slow, and slow above trend | Mirror image: bearish engulfing, price below fast MA, fast below slow, slow below trend |
| Double engulfing (Call1 / Put1) | **on** | A bullish engulfing on the current bar **and** a bullish engulfing on the filter timeframe (bars 1 and 2 of `filter_pa`) | Mirror image on both timeframes |

Note: the double-engulfing families have no moving-average condition. Only the Engulfing families use the MA order.

## Review points

1. **Current-bar repainting.** Both families read `close`, `open` (bar 0) of the signal timeframe. On a live candle these change until the close. Decisions must use closed candles only.
2. **Filter-timeframe timing.** The filter condition reads `filter_pa` bars 1 and 2. The source does not say whether `security()` returns closed bars at those offsets. This must be confirmed on the platform.
3. **Defaults.** Only Call1/Put1 (double engulfing) is on by default. Engulfing is off. This is a likely intended default but not a rule by itself.
4. **Overlap with Strategy 2.** Strategy 2 has the same Engulfing and Double Engulfing shapes (Call/Put and Call1/Put1). The rule must be counted once.
5. **Missing-data guard.** `if (sec ~= nil)` blocks every family when the check resolution is unavailable. No fallback is defined.
6. **No MA condition on double engulfing.** Its only inputs are the current and filter-timeframe candle shapes. Any MA filter a user expects is not in this script.
7. **Repeated shape test.** The current-bar engulfing test is written out separately in the Call and Call1 families; the two must stay identical for the same rule.

## Short-expiry note

The double-engulfing family is the default signal. Its suitability for 2–5 minute expiries must be
measured in the same way as Strategy 1, using closed candles and the replay rules in
`docs/strategies/`.

## Decisions needed before implementation

1. Which families are signals, and which are display only? Default visibility suggests Call1/Put1 only.
2. Confirm the averages and price sources (the index lists were not supplied).
3. Confirm how the platform returns `security()` bars at offsets 1 and 2 (closed or forming).
4. Confirm whether Engulfing (Call/Put) is kept as a separate signal or merged with strategy 2's.

## Implementation status (2026-12-19)

Implemented as pure family functions in `backend/app/strategies/strategy_7.py`, one direction per family per bar, not registered for scoring. Families and open points are in the audit (`docs/audit/audit-2026-12-19.md`). Per-family test-period counts are reported only at or above `QUALITY.min_decided` decided trades.

Only the double-engulfing family is implemented. The engulfing family stays BLOCKED until its averages are supplied. The filter uses complete 5-minute buckets built from one-minute candles; a bucket with a missing minute is never used.
