# Strategy 2: FIBO REI DAS BINARIAS

Replaces the EMA crossover that was proposed earlier. It is an independent factor group, `fibo_levels`.

Source: the owner's Lua indicator "FIBO REI DAS BINARIAS" (levels and formulas below are taken from it).
Code: `backend/app/strategies/fibo_levels.py`; dashboard wiring in `backend/app/dashboard.py`.

## Anchor (no lookahead)

- One-minute charts use the previous **completed UTC daily candle**.
- A candle that is still forming is never used.
- An anchor is used only if it closed at or before the start of the minute being judged.

Other chart timeframes are not defined for this strategy yet; the dashboard reports `INSUFFICIENT_DATA` for them.

## Levels

With `M0 = (low + high) / 2`, `Mx = high`, `Mn = low`:

| Anchor | Tx1 | Tx2 | Tx3 | Tx4 |
|---|---|---|---|---|
| bearish (close < open) | M0 + (high − M0)·0.236 | M0 + (high − M0)·0.618 | M0 + (low − M0)·0.236 | M0 + (low − M0)·0.53 |
| bullish (close > open) | M0 + (high − M0)·0.53 | M0 + (high − M0)·0.236 | M0 + (low − M0)·0.618 | M0 + (low − M0)·0.236 |

**Doji (close = open) and zero range (high = low):** the Lua script leaves Tx1–Tx4 stale. This implementation defines no Tx level, and the strategy abstains (`NEUTRAL`, with the reason). It does not borrow symmetric ratios.

## Direction on the last closed one-minute candle

A level counts as reacting when the candle reaches it within a band of `ZONE_TOLERANCE × (high − low)` of the anchor (`ZONE_TOLERANCE = 0.02`):

- **BUY** for a level when the candle's low reaches it and the candle closes above the band (the level held).
- **SELL** for a level when the candle's high reaches it and the candle closes below the band (the level rejected).

One side across all levels gives that side. Both sides give `NEUTRAL` (conflict). No reaction gives `NEUTRAL`. Levels checked: M0, Mx, Mn, Tx1–Tx4.

## Consensus

Strategy 2 is group `fibo_levels`. The five independent groups are `ma_cross` (1), `fibo_levels` (2), `king` (3), `engulfing` (4, 6, 7, counted once) and `td_count` (5). The default threshold is 4 of 5 groups, with at most one opposing group (`MIN_STRATEGY_CONVERGENCE`, `MAX_OPPOSING_GROUPS`).

## Status today

The recorder holds seconds only since it started, so no completed daily anchor exists until one full UTC day has been recorded without a gap. Until then Strategy 2 reports `INSUFFICIENT_DATA`.
