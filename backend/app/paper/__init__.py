"""Paper-money account: simulated trades on the emitter's signals. No broker is ever contacted.

The account reads the emitter's output file and the stored candles. It never reads or writes an
IQ Option account, never sends an order, and never calls the provider. Its payout is an
assumption (settings.paper_payout), labelled as such everywhere it is shown.
"""
