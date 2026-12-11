# Budget Service

The family budget service of the SmartFamily project.

> **Status:** budgets, categories, expenses, balance, report, the audit log, RabbitMQ events and Prometheus metrics work (stages 1–3 and 5–7 of the [roadmap](docs/ROADMAP.md)). JWT is still planned.
>
> Until JWT is added, requests act as a test user. To act as another family, send the `X-Family-Id` header (any UUID); see [API.md](docs/API.md#authorization-for-now).

## Responsibilities

- a family budget for a period, with a total limit and per-category limits;
- recording expenses;
- the remaining balance and a breakdown by category and by member;
- notifications when spending approaches a limit;
- an audit log: who changed what, and when;
- (if time allows) planned and recurring expenses.

**Not responsible** for users and families (that is `user-service`) or for shopping lists (that is `shopping-service`). The service only knows their `user_id` and `family_id`.

## Running

From the repository root:

```bash
cp .env.example .env      # if you don't have a .env yet
docker compose up --build budget-service
```

If you already have a `.env`, add the `BUDGET_DB_*` variables from `.env.example` to it.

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

`DB_HOST`, `DB_PORT` and `RABBITMQ_HOST` are set directly in `docker-compose.yml`. Without `RABBITMQ_HOST`, events are switched off and the rest of the service works as usual. JWT variables will be added together with the code that uses them.

- Metrics: http://localhost:8002/metrics (Prometheus scrapes them as the `budget-service` job)
- RabbitMQ management UI: http://localhost:15672 (user and password from `.env`)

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
