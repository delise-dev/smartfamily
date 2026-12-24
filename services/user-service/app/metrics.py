"""Prometheus metrics, served at /metrics (HTTP metrics by route template;
/health and /metrics themselves are not counted)."""
from fastapi import FastAPI
from prometheus_client import Counter
from prometheus_fastapi_instrumentator import Instrumentator

REGISTRATIONS = Counter("user_registrations_total", "Accounts created with email and password.")
LOGINS = Counter("user_logins_total", "Login attempts.", ["method", "result"])
ACCOUNTS_DELETED = Counter("user_accounts_deleted_total", "Accounts deleted by their owners.")
FAMILIES_CREATED = Counter("user_families_created_total", "Families created.")
FAMILY_JOINS = Counter("user_family_joins_total", "Users who joined a family with an invite.")
for _method in ("password", "google", "facebook"):
    for _result in ("success", "failure"):
        LOGINS.labels(_method, _result)


def setup_metrics(app: FastAPI) -> None:
    Instrumentator(
        should_group_status_codes=False,
        excluded_handlers=["/health", "/metrics"],
    ).instrument(app).expose(app, include_in_schema=False)
