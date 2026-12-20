# Strategy 5: PROPOSED direction convention (not the owner's source)

The source's Trader Price 2024 defines setup events (count 9 with close against close four bars
earlier) and gives no trade direction. The `td_setup_*` families stay event-only.

The owner approved a proposed direction convention for evaluation:
- An up-count of 9 completes a setup: proposed SELL (`td_reversal_sell`).
- A down-count of 9 completes a setup: proposed BUY (`td_reversal_buy`).

These families are labelled `proposed` (`PROPOSED_FAMILIES` in `app/strategies/strategy_5.py`). They
are selected on training data only, under the same Holm rule as every other family.
