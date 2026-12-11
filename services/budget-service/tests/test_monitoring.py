"""/health and /metrics."""
import main


def metric(client, line_start: str) -> float:
    """The value of the first /metrics line that starts with line_start (0 if absent)."""
    for line in client.get("/metrics").text.splitlines():
        if line.startswith(line_start):
            return float(line.rsplit(" ", 1)[1])
    return 0.0


def test_health_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "budget-service",
                               "checks": {"database": "ok"}}


def test_health_503_when_database_is_down(client, monkeypatch):
    monkeypatch.setattr(main, "check_database", lambda: "error")

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["status"] == "error"


def test_metrics_count_expenses_and_conflicts(client, make_budget, make_expense):
    budget = make_budget()
    expenses_before = metric(client, "budget_expenses_added_total ")
    conflicts_before = metric(client, "budget_version_conflicts_total ")

    make_expense(budget["id"])
    client.patch(f"/budgets/{budget['id']}", json={"version": 9, "name": "X"})

    assert metric(client, "budget_expenses_added_total ") == expenses_before + 1
    assert metric(client, "budget_version_conflicts_total ") == conflicts_before + 1


def test_http_metrics_use_route_templates_and_exact_status(client, make_budget):
    budget = make_budget()
    line = 'http_requests_total{handler="/budgets/{budget_id}",method="PATCH",status="409"}'
    before = metric(client, line)

    client.patch(f"/budgets/{budget['id']}", json={"version": 9, "name": "X"})

    assert metric(client, line) == before + 1


def test_health_and_metrics_are_not_counted(client):
    client.get("/health")

    text = client.get("/metrics").text

    assert 'handler="/health"' not in text
    assert 'handler="/metrics"' not in text


def test_event_metrics_exist_before_any_event(client):
    text = client.get("/metrics").text

    for line in ('budget_events_published_total{event="budget_limit_exceeded"}',
                 'budget_events_dropped_total{reason="queue_full"}',
                 'budget_events_dropped_total{reason="shutdown"}'):
        assert line in text


def test_metrics_endpoint_is_not_in_swagger(client):
    assert "/metrics" not in client.get("/openapi.json").json()["paths"]
