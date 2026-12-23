# Architecture

> Implemented: database, budgets, categories, expenses, balance and report (stages 1–3), audit log, events and metrics (stages 5–7), tests (stage 8), planned expenses (stage 9), JWT (stage 4), consuming `family_left`.

## Place in the system

```
Client (Swagger UI / Telegram bot)
        │ HTTP + JWT
        ▼
 ┌──────────────┐   GET /budgets/{id}/balance   ┌──────────────────┐
 │budget-service│ ◄──────────────────────────── │ shopping-service │
 └──────┬───────┘                               └──────────────────┘
        │        │
        │        └── events ──► RabbitMQ ──► other services
        │                           │
        │   family_left ◄───────────┘  (from user-service)
        ▼
    budget-db (PostgreSQL)
```

- **Synchronous (REST):** `shopping-service` asks for the budget balance, because it needs up-to-date data.
- **Asynchronous (RabbitMQ):** the service announces new expenses and approaching limits; the user's request does not wait for the receivers. It also listens for `family_left` from user-service: it stops accepting the old tokens of a member who left, and deletes the budgets of a family that no longer exists.
- **Database:** its own, `budget-db`. We never touch other services' databases and have no foreign keys to their tables.

## Code layout

```
budget-service/
├── main.py              # app creation, router registration
├── app/
│   ├── config.py        # settings from environment variables
│   ├── database.py      # PostgreSQL connection, session per request
│   ├── auth.py          # current user, from the JWT
│   ├── dependencies.py  # shared FastAPI dependencies (DbSession, User)
│   ├── errors.py        # domain errors and their HTTP responses
│   ├── models.py        # tables (SQLAlchemy)
│   ├── schemas.py       # request and response formats (Pydantic)
│   ├── routers/         # endpoints: budgets, categories, expenses, planned, reports, audit
│   ├── services/        # business logic; audit.py: audit log, limits.py: limit warnings, planned.py: planned expenses, families.py: clean-up after a family is deleted
│   ├── events.py        # publishing events to RabbitMQ (background thread)
│   ├── consumer.py      # receiving events from other services (background thread)
│   └── metrics.py       # Prometheus metrics, /metrics
├── migrations/          # Alembic migrations
├── tests/               # pytest; see "Tests" in README.md
├── alembic.ini
├── Dockerfile
└── requirements.txt
```

The code is synchronous (SQLAlchemy + psycopg 3, plain `def` endpoints). FastAPI runs such endpoints in a thread pool, so they don't block each other, and the code stays simpler than async.

Routers only accept requests and return responses; calculations and rules live in `services/`.

## Key decisions

### Authorization
The service validates the JWT signature itself and reads `user_id`, `family_id` and the role from the token. It does not call `user-service` for this: both share `JWT_SECRET` (HS256). A token stays valid for 60 minutes, so on its own it would keep working for someone who has just left or been removed from the family. To close that gap, budget-service listens for `family_left` and stores the departure time in `family_departures`; a token for that family issued at or before it gets `401`. That costs one primary-key lookup per request. The gap left is the moment until the event arrives: well under a second normally, longer only while RabbitMQ is down. A request can only see its own family's data; for another family's budget we return `404`, so we don't reveal that it exists.

### Concurrent editing
Every family member can edit the budget, so we use optimistic locking:

1. The client reads a record and gets its `version`, for example `3`.
2. When changing it, the client sends `version: 3`.
3. If the database still has `3`, the change is applied and the version becomes `4`.
4. If someone else changed it first, we return `409 Conflict` with `current_version`. The client re-reads the record and tries again.

The check happens twice. The service compares the versions first, and SQLAlchemy's `version_id_col` adds `WHERE version = <old>` to the `UPDATE` itself. The second check catches two requests that pass the first one at the same moment: only one `UPDATE` matches a row, and the other gets `409` too.

### Audit log
Every create, update and delete is written to `audit_log` in the same transaction as the change itself, so the log can never drift from the data. If the change fails (a stale `version`, a duplicate name, a broken rule), its audit row is rolled back with it.

The services call `audit.log_create` / `log_update` / `log_delete` (`app/services/audit.py`) right before `commit()`. For an update, the service takes a `snapshot()` of the record before changing it, and only the fields whose value actually changed are logged. An update that changes nothing writes no row.

Database cascades are not logged row by row: deleting a budget writes one `delete budget` row, although its categories and expenses go too.

The log has no foreign key to `budgets`, so a deleted budget's history stays readable, by its own family only (`family_id` is stored in every row).

### Events
Expenses announce themselves to RabbitMQ (`expense_added`, `budget_limit_warning`, `budget_limit_exceeded`; see [EVENTS.md](EVENTS.md)).

- **Only after the commit.** An event never announces a change that was rolled back. The limit check runs inside the transaction, but the events it finds are published after `commit()`.
- **The request doesn't wait for RabbitMQ.** `events.publish()` only puts the event in an in-memory queue. A background thread owns the RabbitMQ connection (pika's connections aren't thread-safe) and sends events in order. If RabbitMQ is down, the expense is still saved, and the thread retries until RabbitMQ is back (1 s, 2 s, 4 s … up to 30 s).
- **At most once.** Events still in the queue when the container stops are lost after a 5-second grace period. A transactional outbox table would make this "at least once"; for this project it isn't needed yet.
- **Limit crossings, not levels.** A warning is sent when spending *crosses* 80% of a limit, not on every expense above it. To keep two simultaneous expenses from both missing (or both sending) a crossing, adding or changing an expense locks the budget row (`SELECT ... FOR UPDATE`) until the commit, so expense changes of one budget run one after another.

### Receiving events
budget-service has its own durable queue, `budget-service.events`, bound to the events it handles (today: `family_left`). See [EVENTS.md](EVENTS.md#consumed-by-budget-service).

- **Own queue, own connection.** A second background thread consumes; it doesn't share the publisher's connection. The queue is durable, so events sent while budget-service is down are handled when it comes back: the point of using a broker instead of an HTTP call.
- **At least once, idempotent handlers.** A message is acknowledged only after the commit, so it can arrive twice; handlers are written so that a second run changes nothing.
- **Poison messages don't block the queue.** A message that can't be handled is rejected into `budget-service.dead` instead of being retried forever. Only a database outage leads to a retry.

### Database outages
If PostgreSQL is unreachable, every request answers `503` with `{"detail": ...}` and a `Retry-After: 5` header, the same status as `/health`, so clients can tell the problem is temporary. The service recovers by itself when the database is back (`pool_pre_ping`).

### Monitoring
`/metrics` is scraped by Prometheus (job `budget-service` in `monitoring/prometheus.yml`, every 15 s).

| Metric | What it shows |
|--------|---------------|
| `http_requests_total{handler, method, status}` | requests per endpoint (by route template, e.g. `/budgets/{budget_id}`) and status code |
| `http_request_duration_seconds{handler, method}` | latency histogram |
| `budget_expenses_added_total` | expenses recorded |
| `budget_version_conflicts_total` | `409`s because of a stale `version` (optimistic locking at work) |
| `budget_events_published_total{event}` | events accepted by RabbitMQ |
| `budget_events_publish_errors_total` | failed attempts to send (they are retried) |
| `budget_events_queue_size` | events waiting to be sent; growing means RabbitMQ is unreachable |
| `budget_events_dropped_total{reason}` | events never sent (`queue_full`, `shutdown`) |
| `budget_events_consumed_total{event, result}` | events received, by result: `ok`, `invalid` (dead-lettered), `retry` (database down), `failed` (dead-lettered after an error) |
| `budget_events_consumer_connected` | 1 while the consumer is connected to RabbitMQ |

`/health` and `/metrics` themselves are not counted. Counters restart at 0 with the container; Prometheus's `rate()` and `increase()` handle that. The event counters are created at 0 for every event type and loss reason when the service starts, so graphs show 0 instead of "No data".

**Grafana dashboard.** "Budget service", in the SmartFamily folder, shows these metrics in five rows: overview (status, requests per second, share of 5xx, p95 latency, expenses, events waiting), HTTP, budget activity, events and the process (memory, CPU). Grafana loads it on startup from files, so it's the same on every machine:

| File | Purpose |
|------|---------|
| `monitoring/grafana/provisioning/datasources/prometheus.yml` | the Prometheus data source |
| `monitoring/grafana/provisioning/dashboards/smartfamily.yml` | loads every JSON file in `monitoring/grafana/dashboards/` into the SmartFamily folder |
| `monitoring/grafana/dashboards/budget-service.json` | the dashboard |

Changes made in the Grafana UI can't be saved over the file. To change the dashboard, edit it in Grafana, use Export → "Export as JSON", replace `budget-service.json` with it and commit; Grafana picks up file changes within 30 s. Latency percentiles use the high-resolution histogram, which has no endpoint label; per endpoint, the dashboard shows the average, because the per-endpoint histogram has only three buckets (0.1 s, 0.5 s, 1 s).

### Money
Amounts are stored as `NUMERIC(12,2)` and handled as `Decimal` in Python. We don't use `float` because of rounding errors.

### Balance
It isn't stored as a separate field but calculated from expenses: `total_limit − sum of expenses`. The sums are done by PostgreSQL (`SUM ... GROUP BY`), so only the totals travel to Python. For the data volume of a university project this is fast enough, and the balance can never drift from the expenses.
