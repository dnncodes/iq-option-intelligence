# Strategy 4: "Setup CIRCULO Pro" (technical report)

Status: **not implemented.** The script references variables that are never defined, and it computes several signals that it never uses.

## Source facts
- EMAs: micro trend EMA(close, 10); macro trend EMA(close, 100); fast EMA(hlc3, 3); slow EMA(hlc3, 13).
- Channel: highest high and lowest low over 10 bars (plotted as "Resistencia" and "Suporte").
- Bar colouring: green when `TA` (close above prior close, close above micro EMA, micro EMA rising); red when `TB` (mirror); otherwise neutral. Plotted on a 1-minute security guard.
- Shape markers: bullish and bearish engulfing (circles), and two-bar "UP/DOWN" arrows.
- A `method_id` input with one option, "M5", is declared but not used.

## Review points
1. **Undefined names.** `upline_color` and `lowline_color` are used in the channel plots but never defined. `bar_color` is local to an `if` block, so its scope must be checked.
2. **Computed but unused.** The macro EMA(100) and the fast/slow crossover flags `ENC` and `ENV` are calculated but do not affect any marker.
3. **Pattern conditions use `close[2] >= open` and `close[2] <= open`.** Both sides of the engulfing rule must be confirmed as intended.
4. **Timeframe.** The colouring uses a 1-minute security call, while the markers use the chart's own bars. The signal timeframe is therefore ambiguous.
5. **Repaint.** All markers read the current bar. They must be evaluated on closed candles only.
6. **Source contains credential-looking text in comments.** See the warning in the cover note. Those lines were not copied.

## Short-expiry note
The 1-minute guard and the 10-bar channel suit short expiries, but the source gives no expiry rule. It needs the same measurement as the other strategies.

## Implementation status (2026-12-19)

Implemented as pure family functions in `backend/app/strategies/strategy_4.py`, one direction per family per bar, not registered for scoring. Families and open points are in the audit (`docs/audit/audit-2026-12-19.md`). Per-family test-period counts are reported only at or above `QUALITY.min_decided` decided trades.
