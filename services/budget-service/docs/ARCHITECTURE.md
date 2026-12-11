# Architecture

> Implemented: database, budgets, categories, expenses, balance and report (stages 1–3), audit log (stage 5). JWT, events and metrics are still a design.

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
        ▼
    budget-db (PostgreSQL)
```

- **Synchronous (REST):** `shopping-service` asks for the budget balance, because it needs up-to-date data.
- **Asynchronous (RabbitMQ):** the service announces new expenses and approaching limits. The user's request does not wait for the receivers.
- **Database:** its own, `budget-db`. We never touch other services' databases and have no foreign keys to their tables.

## Code layout

```
budget-service/
├── main.py              # app creation, router registration
├── app/
│   ├── config.py        # settings from environment variables
│   ├── database.py      # PostgreSQL connection, session per request
│   ├── auth.py          # current user (stub now, JWT in stage 4)
│   ├── dependencies.py  # shared FastAPI dependencies (DbSession, User)
│   ├── errors.py        # domain errors and their HTTP responses
│   ├── models.py        # tables (SQLAlchemy)
│   ├── schemas.py       # request and response formats (Pydantic)
│   ├── routers/         # endpoints: budgets, categories, expenses, reports, audit
│   ├── services/        # business logic; audit.py writes the audit log (limit warnings later)
│   └── events.py        # (planned) publishing events to RabbitMQ
├── migrations/          # Alembic migrations
├── tests/               # (planned)
├── alembic.ini
├── Dockerfile
└── requirements.txt
```

The code is synchronous (SQLAlchemy + psycopg 3, plain `def` endpoints). FastAPI runs such endpoints in a thread pool, so they don't block each other, and the code stays simpler than async.

Routers only accept requests and return responses; calculations and rules live in `services/`.

## Key decisions

### Authorization
The service validates the JWT signature itself and reads `user_id`, `family_id` and the role from the token. It does not call `user-service` for this. A request can only see its own family's data; for another family's budget we return `404`, so we don't reveal that it exists.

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

### Money
Amounts are stored as `NUMERIC(12,2)` and handled as `Decimal` in Python. We don't use `float` because of rounding errors.

### Balance
It isn't stored as a separate field but calculated from expenses: `total_limit − sum of expenses`. The sums are done by PostgreSQL (`SUM ... GROUP BY`), so only the totals travel to Python. For the data volume of a university project this is fast enough, and the balance can never drift from the expenses.
