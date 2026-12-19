# Strategy 6: "IQSignal" (technical report)

Status: **not implemented.** The rule is clear, but it has an unreviewed condition and a duplicate of a rule already in Strategy 4.

## Source facts
- Overlay on price. Two inputs: call colour (green) and put colour (red).
- **Call (BUY)** when: `close[1] < open[1]` (prior bar red), `close > open` (current bar green), `close > high[1]`, and `close[1] >= open` (the bullish engulfing rule).
- **Put (SELL)** when: `close[1] > open[1]` (prior bar green), `close < open`, `close < low[1]`, and `close[1] <= open`.
- Markers: an up arrow below the bar for a call, a down arrow above the bar for a put, both labelled "IQSignal".

## Review points
1. **Engulfing condition.** The call rule uses `close[1] >= open`, while the bearish engulfing in Strategy 4 uses `close[2] <= open`. Confirm which bar's open the rule should compare against.
2. **Current-bar repaint.** The rule reads the current bar's close. It must be evaluated only after the bar closes.
3. **No trend filter.** Single-bar engulfing signals often fire in choppy markets. A filter may be needed for 2–5 minute expiries.
4. **Shared shape with Strategy 4.** Strategy 4 contains the same engulfing shapes. Only one set can be registered without double counting.

## Short-expiry note
Single-bar patterns are the closest match to short expiries in this set. Their accuracy must be measured per expiry before any claim is made.

## Implementation status (2026-12-19)

Implemented as pure family functions in `backend/app/strategies/strategy_6.py`, one direction per family per bar, not registered for scoring. Families and open points are in the audit (`docs/audit/audit-2026-12-19.md`). Per-family test-period counts are reported only at or above `QUALITY.min_decided` decided trades.
