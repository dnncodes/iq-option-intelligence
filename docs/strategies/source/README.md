# Strategy source files

Cleaned copies of the strategy scripts the owner supplied on 2026-12-18. These files are the
input for implementing and reviewing the strategies. They are not yet executed by the platform.

## Mapping to registry slots

| File | Slot | Strategy (from the source) | Review note |
|---|---|---|---|
| `strategy_1_everton_script.txt` | strategy_1 | @EvertonScript, MA-difference cross | Reference for Strategy 1 |
| `strategy_2_assaltando_a_iq1.txt` | strategy_2 | ASSALTANDO A IQ1 | See `docs/strategies/strategy_2.md` |
| `strategy_3_king.txt` | strategy_3 | King, SMA/EMA cross with colour filter | |
| `strategy_4_setup_circulo_pro.txt` | strategy_4 | Setup CIRCULO Pro | Uses `upline_color` and `lowline_color`, which are never declared |
| `strategy_5_trader_price_2024.txt` | strategy_5 | Trader Price 2024, TD-style count | `method_id` is set three times; only the last is effective |
| `strategy_6_iqsignal.txt` | strategy_6 | IQSignal, engulfing arrows | |
| `strategy_7_double_engulfing.txt` | strategy_7 | Double Engulfing (MA-filtered engulfing plus a higher-timeframe engulfing) | **Name mismatch:** `docs/strategies/strategy_7.md` describes "SCRIPT GAP TRADER", a different script. Confirm which one slot 7 holds |

Reference files (not strategy slots):

| File | What it is |
|---|---|
| `ref_everton_trader_ofc_levels.txt` | @EvertonTraderOfc wrapper; plots 15-minute high and low levels only, no signal |
| `ref_fitrader_zigzag.txt` | @fitrader zigzag-style pivot indicator |
| `ref_trader_price_1_ma_cross.txt` | "1- Trader Price", same logic as strategy_1 with different colours and labels |

## What was removed from the paste

- Lines containing what look like login or session strings. **These were not saved anywhere.**
- Repeated "IQ OPTION SCRIPT" and "NEXT ONE HERE" separator blocks.
- Repeated `-- start lines / --colors / --linecolors` blocks.
- Repeated copies of the m15 levels wrapper that appear inside several scripts. The wrapper is kept once, in `ref_everton_trader_ofc_levels.txt`.

Everything else is kept as written, including Portuguese comments and commented-out code.

## Review notes

Fixed on branch `strategies/source-cleaned` after the first `/code-review` run (choices to confirm
are marked in each file):
- Strategy 4: `upline_color` and `lowline_color` are now declared (defaults `red` and `green`, a choice).
- Strategy 2: the signal average is now an explicit input, `Signal_average`, default `2` (a choice).
- Zigzag reference: `reverse_range` no longer divides by 100 twice.

Still open:

- **Duplicate conditions (strategy_1, ref_trader_price_1):** `buyCondition` and `sellCondition` are each assigned twice. In `strategy_1_everton_script.txt` the first assignment is commented out with a note. In `ref_trader_price_1_ma_cross.txt` both lines are kept as in the source. Either way, only the second assignment takes effect.
- **Signal-average index (strategy_2):** `averages[Signal_period]` indexes with the period, not an average choice.
- **Undeclared colours (strategy_4):** `upline_color` and `lowline_color` are used but not defined.
- **Multiple method_id (strategy_5):** three `method_id` inputs are set; only the last one is effective.
- **Zigzag reversal distance (ref_fitrader_zigzag):** `percentage` is divided by 100 and then again in `reverse_range`.
- **Strategy 7 name mismatch:** the paste is "Double Engulfing", but `docs/strategies/strategy_7.md` reviews "SCRIPT GAP TRADER". One of the two is wrong for slot 7.
- **Overlap:** Double Engulfing's engulfing rules are the same family as strategy_2's Engulfing and Double Engulfing signals. Count them once.

## Security

The original paste contains login-looking strings, and the owner should rotate the IQ Option
password. Keep credentials in `.env` only, never in these files.
