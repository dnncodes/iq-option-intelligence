# Strategy 1: moving-average crossover (EvertonScript)

Status: **registered in slot `strategy_1`.** The price source is the close of completed candles.

## Security note

The supplied script contains many comment lines with credential-like strings labelled "IQ OPTION LOGIN". They are not in this repository, and they are not used anywhere. Treat them as exposed. Rotate the IQ Option password and session, and do not share scripts that contain them.

## What the signal logic is

| Element | Definition |
|---|---|
| Fast MA | SMA of the source, period 1 (the source itself) |
| Slow MA | SMA of the source, period 34 |
| Difference | fast − slow |
| Signal | WMA of the difference, period 5 (newest value has weight 5) |
| BUY | difference crosses up through signal: now above, previously below |
| SELL | difference crosses down through signal: now below, previously above |
| Otherwise | NEUTRAL |
| Not enough history | UNAVAILABLE (needs 39 closed candles) |

Implemented in `backend/app/strategies/strategy_1.py`.

## Source details and what was left out

- **Duplicate conditions.** Each condition is assigned twice. The second assignment wins, so the `not (...)` clauses in the first assignments are not part of the rule.
- **15-minute high and low plot.** The `m15` block plots the high and low of the 15-minute candle. It is a level overlay with no direction, so it is excluded from the signal.
- **Other instrument blocks.** The script has three `instrument{...}` declarations and some unused inputs, including `Exibir_tracamento`. Their only effect is display, so they are excluded.
- **Price source.** `inputs[MaValue]` depends on a list of titles that was not supplied. The owner chose the close price, so the template uses the close of completed candles.

## Review points

1. **Closed candles only.** The crossover reads the last two values. The caller must pass closed candles only, because a crossover on a forming candle can appear and disappear before the close.
2. **Ties.** When the difference equals its signal, the result is NEUTRAL. A flat series is therefore NEUTRAL.
3. **Sensitivity.** A fast period of 1 makes the difference track the source closely, so crossovers will be frequent in choppy markets. This is a statistical question for the validation phase, not a code issue.
4. **No probability.** The output is only a direction. Any percentage requires separate calibration.

## Tests

`backend/tests/test_strategy_1.py` covers SMA and WMA values, the not-enough-history case, a BUY and a SELL crossover on sequences checked by hand (the BUY case gives a slow SMA of 13.82 and a difference of 26.18), a flat series, and a steady rise.

## Verification (2026-12-18)

- `backend/tests/test_strategy_1_reference.py` compares the production crossover with a naive reference written from the definitions. It agrees on about 8,000 prefixes of random walks and on a structured series.
- Replay on the 7,424 stored EUR/USD one-minute candles in two contiguous runs (301 and 7,199 candles, split by the weekend closure): 1,128 BUY windows, 1,128 SELL windows, 5,168 NEUTRAL. A crossover therefore occurs in about 30% of windows, roughly one every three minutes. This is a frequency measure only. It is not a win rate, and no probability is derived from it.

## Open items

- Check that the live candle feed supplies completed candles in order. The template ignores any candle still forming.
- Confirm the script's list of source titles matches close, as chosen by the owner.
