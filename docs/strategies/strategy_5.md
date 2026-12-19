# Strategy 5: "Trader Price 2024" (technical report)

Status: **not implemented.** The script gives count markers and levels, not a direction rule, and it contains a self-referencing variable.

## Source facts
- Sequential count: `TDU` counts consecutive bars with `close > close[4]`; `TDD` counts consecutive bars with `close < close[4]`. Counts 1–9 are plotted as markers.
- Setup: a sell setup when `close > close[4]` and the up count reaches 9. A buy setup when `close < close[4]` and the down count reaches 9.
- Levels: on a setup, a high and low are captured from the surrounding bars (the sell high is the max of the last four highs; the buy low is the min of the last four lows). Levels are plotted, not traded.
- Version labelled "Gratuita" (free). Contact and group handles are given as inputs.
- A second block in the paste (titled "1- Trader Price") is a moving-average crossover with fast SMA(1), slow SMA(34) and WMA(5) signal. It is the same core logic as Strategy 1. It sits between the Strategy 5 and Strategy 6 headings, so it is treated as part of Strategy 5 until confirmed.

## Review points
1. **Self-referencing count.** `TDU = iff(..., TDU[1] + 1, 0)` refers to `TDU` before it is assigned. The platform's behaviour for the first bars must be confirmed.
2. **Direction is not defined.** Count 9 marks a setup, but the script does not say whether to trade the reversal or the continuation.
3. **Duplicate inputs.** Three `method_id` declarations reuse the same name, and two sets of strings are declared. Only the last one is effective.
4. **Setup level indices.** The buy high uses `high[8]`, `high[7]`, `high[6]` and `high[5]`, while the buy low uses bars 0 to 3. The indices are not symmetric and need a check against the intended pattern.
5. **Crossover block duplicates Strategy 1.** Same fast/slow/signal periods and same crossover rule. Only one of them can be registered without double-counting.
6. **Vendor-supplied script.** It is labelled free and includes a contact handle. Attribution is not a problem for implementation, but the rule must be written from our own definition.

## Short-expiry note
Count-based signals are slow (nine bars minimum). They are a poor fit for 2–5 minute expiries unless the timeframe is short.

## Implementation status (2026-12-19)

Implemented as pure family functions in `backend/app/strategies/strategy_5.py`, one direction per family per bar, not registered for scoring. Families and open points are in the audit (`docs/audit/audit-2026-12-19.md`). Per-family test-period counts are reported only at or above `QUALITY.min_decided` decided trades.

Only setup events are produced (`td_setup_sell` at count 9 of close below close[4] is the mirror). No BUY or SELL direction is produced because the source does not state one. The first count starts at bar 4 (reading of TDU[1] + 1), to be confirmed by the owner.
