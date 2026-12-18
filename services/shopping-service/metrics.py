from fastapi import FastAPI
from prometheus_client import Counter
from prometheus_fastapi_instrumentator import Instrumentator

ITEMS_PURCHASED = Counter(
    "shopping_items_purchased_total",
    "Total number of shopping items marked as purchased.",
)
EVENTS_PUBLISHED = Counter(
    "shopping_events_published_total",
    "Events successfully sent to RabbitMQ.",
    ["event"],
)
EVENTS_FAILED = Counter(
    "shopping_events_failed_total",
    "Events that failed to send to RabbitMQ.",
    ["event"],
)

# Ставим 0 заранее, чтобы на графиках в Grafana сразу был 0, а не "No data"
EVENTS_PUBLISHED.labels(event="item_purchased")
EVENTS_FAILED.labels(event="item_purchased")


def setup_metrics(app: FastAPI) -> None:
    Instrumentator(
        should_group_status_codes=False,
        excluded_handlers=["/health", "/metrics"],
    ).instrument(app).expose(app, include_in_schema=False)