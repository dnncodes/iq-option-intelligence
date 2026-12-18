# Strategy 7: "SCRIPT GAP TRADER" (technical report)

Status: **not implemented.** The script combines three unrelated parts, and it has a duplicated condition and an undefined name.

## Source facts
1. **Fractal-style levels.** Two helper functions (`a` and `e`) set a level from the bar two back when it is the highest high (or lowest low) of the last five bars. Those levels are drawn as horizontal lines "High" and "Low".
2. **Range lines.** Horizontal lines at the highest high and lowest low over 60, 100, 150 and 200 bars.
3. **Moving-average crossover.** Fast SMA(1), slow SMA(34) and WMA(5) of the difference. This is the same core as Strategy 1 and Strategy 5's crossover block. Buy marks fire when the difference crosses up through its signal; sell marks fire on the opposite cross. Markers use a cross shape.

## Review points
1. **Duplicated condition.** `buyCondition` and `sellCondition` are each assigned twice. The second assignment wins, and the first is redundant.
2. **Undefined name.** `hline(h, "High", color, high_width)` uses `high_width`, which is not defined. Only `width` is declared.
3. **Series source.** The crossover reads the "Ma Value" selection index. That list was not supplied, so the price source is unknown, as with Strategies 1 and 2.
4. **Overlap with Strategy 1.** The crossover rule is identical in periods and logic. It must be counted once.
5. **Fractal lines are not signals.** They are drawn levels only. No trade rule uses them.
6. **Source contains credential-looking text in comments.** See the warning in the cover note. Those lines were not copied.

## Short-expiry note
The crossover is the only signal here. Its suitability for 2–5 minute expiries must be measured in the same way as Strategy 1.
