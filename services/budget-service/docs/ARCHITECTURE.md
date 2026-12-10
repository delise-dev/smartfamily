# Architecture

> This is a design proposal: there is no code for it yet.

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

## Planned code layout

```
budget-service/
├── main.py              # app creation, router registration
├── app/
│   ├── config.py        # settings from environment variables
│   ├── database.py      # PostgreSQL connection
│   ├── auth.py          # JWT validation
│   ├── models.py        # tables (SQLAlchemy)
│   ├── schemas.py       # request and response formats (Pydantic)
│   ├── routers/         # endpoints: budgets, categories, expenses, reports
│   ├── services/        # business logic: balance, audit, limits
│   └── events.py        # publishing events to RabbitMQ
├── tests/
├── Dockerfile
└── requirements.txt
```

Routers only accept requests and return responses; calculations and rules live in `services/`.

## Key decisions

### Authorization
The service validates the JWT signature itself and reads `user_id`, `family_id` and the role from the token. It does not call `user-service` for this. A request can only see its own family's data; for another family's budget we return `404`, so we don't reveal that it exists.

### Concurrent editing
Every family member can edit the budget, so we use optimistic locking:

1. The client reads a record and gets its `version`, for example `3`.
2. When changing it, the client sends `version: 3`.
3. If the database still has `3`, the change is applied and the version becomes `4`.
4. If someone else changed it first, we return `409 Conflict`. The client re-reads the record and tries again.

### Audit log
Every create, update and delete is written to `audit_log` in the same transaction as the change itself, so the log can never drift from the data.

### Money
Amounts are stored as `NUMERIC(12,2)` and handled as `Decimal` in Python. We don't use `float` because of rounding errors.

### Balance
It isn't stored as a separate field but calculated from expenses: `total_limit − sum of expenses`. For the data volume of a university project this is fast enough.
