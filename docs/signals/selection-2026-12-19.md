# Signal selection, 2026-12-19

Scope: 286 catalogue symbols, stored one-minute candles, closed candles only. Families of strategies 3–7 plus the strategy 5 candidate reversal. Code: `backend/app/evaluation/selection.py`, `multiplicity.py`, `profit.py`.

## Method

- Each symbol is split by time: first half trains, second half tests (QUALITY.train_fraction 0.5), with the QUALITY embargo.
- Admission is a hypothesis test on TRAINING trades at 3 minutes, one test per family. H1: win rate above 0.5, one-sided, normal approximation with continuity correction. Only families with at least 200 decided trades are tested.
- Holm step-down controls the family-wise error rate at alpha = 0.05 across all tested families. An admitted family also needs a training rate above 0.5.
- Admitted families vote on each candle, weighted by the Wilson lower bound minus 0.5. A candle where BUY and SELL both fire emits no signal.
- The combined signal is scored on TEST trades only. Held-out families get Benjamini-Hochberg control at q = 0.05 for transparency.

## Multiplicity correction (m = 14 tested families)

Holm-adjusted p-values are all at least 0.895 (smallest: `strategy_4.bear_down`, raw p 0.0639). None is rejected at alpha 0.05.

## Result

- Families admitted: **0 of 14**. Held-out FDR set: empty.
- Combined signals emitted: **0**. Conflicts: 0.
- Every family sits at about 50% on both training and test trades:

| Family | Train decided | Train rate | Train CI | Test rate | Test CI |
|---|---|---|---|---|---|
| strategy_3.crossover_buy | 35,695 | 0.4917 | [0.4865, 0.4969] | 0.4973 | [0.4921, 0.5024] |
| strategy_3.crossover_sell | 35,730 | 0.5003 | [0.4951, 0.5055] | 0.4959 | [0.4907, 0.5011] |
| strategy_3.pattern_buy | 84,656 | 0.4937 | [0.4903, 0.4971] | 0.5000 | [0.4967, 0.5034] |
| strategy_3.pattern_sell | 86,547 | 0.5003 | [0.4970, 0.5036] | 0.4940 | [0.4906, 0.4974] |
| strategy_4.bear_down | 67,988 | 0.5029 | [0.4992, 0.5067] | 0.4966 | [0.4928, 0.5004] |
| strategy_4.bear_engulfing | 84,456 | 0.4985 | [0.4951, 0.5019] | 0.4967 | [0.4933, 0.5001] |
| strategy_4.bull_engulfing | 83,427 | 0.4939 | [0.4905, 0.4973] | 0.5018 | [0.4984, 0.5052] |
| strategy_4.bull_up | 67,489 | 0.4986 | [0.4948, 0.5023] | 0.5004 | [0.4967, 0.5042] |
| strategy_5.td_reversal_buy (candidate) | 15,738 | 0.4996 | [0.4917, 0.5074] | 0.5049 | [0.4970, 0.5128] |
| strategy_5.td_reversal_sell (candidate) | 15,346 | 0.5025 | [0.4946, 0.5104] | 0.5100 | [0.5022, 0.5178] |
| strategy_6.engulfing_buy | 43,063 | 0.4947 | [0.4900, 0.4995] | 0.5004 | [0.4957, 0.5051] |
| strategy_6.engulfing_sell | 43,975 | 0.5002 | [0.4955, 0.5048] | 0.4960 | [0.4913, 0.5007] |
| strategy_7.double_engulfing_buy | 4,189 | 0.4927 | [0.4776, 0.5079] | 0.4981 | [0.4832, 0.5131] |
| strategy_7.double_engulfing_sell | 4,332 | 0.4836 | [0.4688, 0.4985] | 0.4944 | [0.4794, 0.5094] |


## Reading the result

- The strategy 5 candidate reversal sell has a held-out rate of 0.510 (lower bound 0.502). Its training result is not significant after Holm correction, so it is not admitted. Admission on training data prevents a held-out result from being picked out after the fact.
- No family shows an edge that survives the correction. The honest signal output is none.

## Status of the open items

- **Signal sending: not met, by design.** No family qualifies, so there is nothing to send. Nothing is wired to any outward channel. This item only closes if a family passes Holm on training data and then holds on test data.
- **Multiple testing: addressed.** Holm at alpha 0.05 across all tested families; Benjamini-Hochberg reported on held-out results.
- **Payout and breakeven: NOT verified.** `app/evaluation/profit.py` refuses to compute expected value while `QUALITY.payout_ratio` is None. Closing this needs a verified payout from the provider (docs/provider-verification.md), which has not been done. No profitability is claimed.
