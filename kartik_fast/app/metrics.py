from prometheus_client import Counter, Histogram

MESSAGES_INGESTED = Counter(
    "messages_ingested_total",
    "Total messages ingested"
)

INGEST_LATENCY = Histogram(
    "message_ingest_latency_seconds",
    "Webhook ingest latency"
)
