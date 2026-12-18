"""Market data ingestion: reconnect policy, bounded queues and validation.

No live provider is wired up here. Live adapters are added only after the
protocol is verified from observed traffic.
"""
