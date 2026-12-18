def test_health(client):
    assert client.get("/health").json() == {
        "status": "ok", "service": "user-service", "checks": {"database": "ok"}}


def test_metrics(client, signup):
    signup()
    text = client.get("/metrics").text
    assert "user_registrations_total" in text and "user_logins_total" in text
    assert "http_requests_total" in text
