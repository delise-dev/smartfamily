"""Prometheus metrics, served at /metrics.

HTTP metrics come from prometheus-fastapi-instrumentator: request count, latency
and sizes per endpoint (by route template, e.g. /budgets/{budget_id}), method and
status code. /health and /metrics themselves are not counted.

Business metrics are defined here and incremented by the services. Counters
start at 0 again when the container restarts; Prometheus's rate() and
increase() handle that.
"""
from fastapi import FastAPI
from prometheus_client import Counter
from prometheus_fastapi_instrumentator import Instrumentator

EXPENSES_ADDED = Counter(
    "budget_expenses_added_total",
    "Expenses recorded (counted after the commit).",
)
VERSION_CONFLICTS = Counter(
    "budget_version_conflicts_total",
    "Changes rejected with 409 because the record was changed by someone else.",
)


def setup_metrics(app: FastAPI) -> None:
    Instrumentator(
        should_group_status_codes=False,  # keep 404 and 409 apart, not just "4xx"
        excluded_handlers=["/health", "/metrics"],
    ).instrument(app).expose(app, include_in_schema=False)
