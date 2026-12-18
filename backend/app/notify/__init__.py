"""Telegram delivery of validated signals and their results.

Only Strategy 1 signals that are valid and come from a live feed are posted. Each
signal is posted once, and its result is posted after its expiry. Nothing is posted
unless TELEGRAM_ENABLED=true; otherwise the notifier only logs what it would send.
"""
