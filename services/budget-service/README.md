# Budget Service

The family budget service of the SmartFamily project.

> **Status:** budgets, categories, expenses, balance, report, the audit log, RabbitMQ events and Prometheus metrics work (stages 1–3 and 5–7 of the [roadmap](docs/ROADMAP.md)), covered by pytest tests (stage 8). Planned and monthly expenses work too (stage 9). Requests are authorized with the JWT from user-service (stage 4). The service also receives the `family_left` event from user-service: a member who left loses access at once, and a deleted family's budgets are deleted.
>
> To use the API you need a token from user-service; see [API.md](docs/API.md#authorization).

## Responsibilities

- a family budget for a period, with a total limit and per-category limits;
- recording expenses;
- the remaining balance and a breakdown by category and by member;
- notifications when spending approaches a limit;
- an audit log: who changed what, and when;
- planned and monthly expenses, which any family member can change, pay or skip;
- reacting to the `family_left` event from user-service: a member who left loses access at once, even with a token that hasn't expired yet; a deleted family's budgets are deleted.

**Not responsible** for users and families (that is `user-service`) or for shopping lists (that is `shopping-service`). The service only knows their `user_id` and `family_id`.

## Running

From the repository root:

```bash
cp .env.example .env      # if you don't have a .env yet
docker compose up --build budget-service
```

If you already have a `.env`, add the `BUDGET_DB_*` variables and `JWT_SECRET` from `.env.example` to it.

Database migrations (Alembic) run automatically when the container starts.

- Health check: http://localhost:8002/health
- Swagger UI: http://localhost:8002/docs

## Environment variables

| In `.env`            | Inside the container | Purpose           |
|----------------------|----------------------|-------------------|
| `BUDGET_DB_USER`     | `DB_USER`            | database user     |
| `BUDGET_DB_PASSWORD` | `DB_PASSWORD`        | database password |
| `BUDGET_DB_NAME`     | `DB_NAME`            | database name     |
| `RABBITMQ_USER`      | `RABBITMQ_USER`      | RabbitMQ user (shared with the `rabbitmq` container) |
| `RABBITMQ_PASS`      | `RABBITMQ_PASSWORD`  | RabbitMQ password |
| `JWT_SECRET`         | `JWT_SECRET`         | checks the login tokens |

`DB_HOST`, `DB_PORT` and `RABBITMQ_HOST` are set directly in `docker-compose.yml`. Without `RABBITMQ_HOST`, events are switched off and the rest of the service works as usual.

`JWT_SECRET` must be the same as in user-service, which signs the tokens. It is required and must have at least 32 characters; otherwise the service refuses to start.

- Metrics: http://localhost:8002/metrics (Prometheus scrapes them as the `budget-service` job)
- Grafana dashboard: http://localhost:3000 → Dashboards → SmartFamily → **Budget service** (user and password from `.env`; start it with `docker compose up -d grafana`)
- RabbitMQ management UI: http://localhost:15672 (user and password from `.env`)

## Tests

The tests use a real PostgreSQL: the `budget-db` container, but a separate database, `<BUDGET_DB_NAME>_test`. It is dropped, re-created and migrated at the start of every run, so your development data is never touched, and the migrations are tested too. RabbitMQ is not needed: the tests check which events would be published.

From the repository root:

```bash
docker compose up -d budget-db
docker compose run --rm --no-deps -e PYTHONDONTWRITEBYTECODE=1 \
  -v ./services/budget-service:/app budget-service \
  sh -c "pip install -q -r requirements-dev.txt && pytest"
```

The `-v` mounts your current code, so you don't need to rebuild the image after changing a test. `PYTHONDONTWRITEBYTECODE=1` stops the container (which runs as root) from leaving root-owned `__pycache__` folders in your working copy. Test tools (`requirements-dev.txt`) are not part of the production image, so pip installs them in the throwaway container on every run.

Useful variants: `pytest tests/test_events.py` (one file), `pytest -k audit` (by name), `pytest -x` (stop at the first failure).

**CI:** GitHub Actions runs the same tests, plus `alembic check` (models and migrations must match), on every pull request into `main` (whatever it changes: `test` is a required check) and on `main` after a merge. The workflow is [`.github/workflows/budget-service.yml`](../../.github/workflows/budget-service.yml); results are in the PR's "Checks" and in the repository's Actions tab.

| File | What it covers |
|------|----------------|
| `test_budgets.py`, `test_categories.py`, `test_expenses.py` | CRUD, validation, `409` on a stale `version` (also two requests at once), other families get `404` |
| `test_auth.py` | every endpoint needs a token; invalid, expired and forged tokens get `401`, no family gets `403` |
| `test_reports.py` | `/balance` and `/report` sums |
| `test_planned.py` | planned expenses: CRUD, pay and skip, monthly, carry-over, `409` on a stale `version` (also two payments at once), balance, audit |
| `test_audit.py` | what is logged and what isn't, history after deleting a budget |
| `test_events.py` | which events are published, the 80% / 100% thresholds, simultaneous expenses |
| `test_monitoring.py` | `/health` and `/metrics` |
| `test_consumer.py` | received events: a member who left gets `401` with old tokens but works after rejoining, a deleted family's budgets are removed, other families are untouched, a repeated event is harmless, broken messages are dead-lettered, a database outage means retry (and `503` for API requests) |

## Changing the database schema

1. Change the models in `app/models.py`.
2. Generate a migration (the containers must be running):
   ```bash
   docker compose exec budget-service alembic revision --autogenerate -m "add something"
   ```
   The file appears in `migrations/versions/` inside the container. Copy it out with `docker compose cp` (or write it by hand), and review it before committing.
3. Rebuild: `docker compose up --build budget-service` applies it.
4. `docker compose exec budget-service alembic check` must say "No new upgrade operations detected".

## Documentation

| File | Contents |
|------|----------|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | the service's place in the system, code layout, key decisions |
| [docs/API.md](docs/API.md) | endpoints, request examples, error codes |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | database tables |
| [docs/EVENTS.md](docs/EVENTS.md) | RabbitMQ events |
| [docs/ROADMAP.md](docs/ROADMAP.md) | work plan and open questions for the team |
