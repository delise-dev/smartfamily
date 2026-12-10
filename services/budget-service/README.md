# Budget Service

The family budget service of the SmartFamily project.

> **Status:** only the skeleton is ready, `/health` works. Everything else in `docs/` describes what we plan to build.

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

- Health check: http://localhost:8002/health
- Swagger UI: http://localhost:8002/docs

## Environment variables

| In `.env`            | Inside the container | Purpose           |
|----------------------|----------------------|-------------------|
| `BUDGET_DB_USER`     | `DB_USER`            | database user     |
| `BUDGET_DB_PASSWORD` | `DB_PASSWORD`        | database password |
| `BUDGET_DB_NAME`     | `DB_NAME`            | database name     |

`DB_HOST` and `DB_PORT` are set directly in `docker-compose.yml`. JWT and RabbitMQ variables will be added together with the code that uses them.

## Documentation

| File | Contents |
|------|----------|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | the service's place in the system, code layout, key decisions |
| [docs/API.md](docs/API.md) | endpoints, request examples, error codes |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | database tables |
| [docs/EVENTS.md](docs/EVENTS.md) | RabbitMQ events |
| [docs/ROADMAP.md](docs/ROADMAP.md) | work plan and open questions for the team |
