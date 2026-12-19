# Strategy 3: "King" (technical report)

Status: **not implemented.** Entry logic is clear, but the rule has an unresolved choice and a pattern that needs confirmation.

## Source facts
- Indicators: SMA (default period 21) and EMA (default period 5) of close. Overlay on price.
- Buy: `(close > SMA AND bars[-3] red, bars[-2] green, bars[-1] green)` OR `EMA crosses above SMA`.
- Sell: the mirror image (`close < SMA` AND red-green-green inverted, OR `EMA crosses below SMA`).
- Markers: two shape variants per side. "Buy EMA-SMA" and "Sell EMA-SMA" are the crossover-only signals.
- Colours and widths are user inputs. The script has no expiry or timeframe rule.

## Review points
1. **Two signal sources, OR-combined.** The pattern branch and the crossover branch fire independently. A single direction per bar needs the same combination decision as Strategy 2.
2. **Crossover definition.** `crossover(s1, s2)` tests `s1[1] <= s2[1] and s1 > s2`. The current value is used without the `[0]` form, so the function depends on the platform's implicit-current convention. Confirm this matches the platform before porting.
3. **Pattern is a three-bar filter.** It reads `open` and `close` of the last three completed bars. On the live feed the last bar may still be forming, so it must be evaluated on closed candles only.
4. **Same bar, both sides.** The pattern can make buy and sell true only on contradictory bars, but the code does not exclude both firing on one bar. Needs a rule.

## Short-expiry note
The source has no expiry. Its signals are bar-close events, so 2–5 minute expiries would need the close-to-expiry measurement described in the storage plan.

## Implementation status (2026-12-19)

Implemented as pure family functions in `backend/app/strategies/strategy_3.py`, one direction per family per bar, not registered for scoring. Families and open points are in the audit (`docs/audit/audit-2026-12-19.md`). Per-family test-period counts are reported only at or above `QUALITY.min_decided` decided trades.
