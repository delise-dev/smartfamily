# API

> A draft contract. Only `GET /health` is implemented so far. Once implemented, the source of truth will be Swagger UI: http://localhost:8002/docs

Base URL: `http://localhost:8002` from outside, `http://budget-service:8000` from other containers.

All endpoints except `/health` and `/metrics` require the header `Authorization: Bearer <JWT>`.

## Endpoints

| Method | Path | What it does |
|--------|------|--------------|
| GET | `/health` | liveness check |
| GET | `/metrics` | Prometheus metrics |
| POST | `/budgets` | create a budget |
| GET | `/budgets` | list the family's budgets (`?active=true` for the current one only) |
| GET | `/budgets/{id}` | one budget with its categories |
| PATCH | `/budgets/{id}` | update a budget (requires `version`) |
| DELETE | `/budgets/{id}` | delete a budget |
| POST | `/budgets/{id}/categories` | add a category with a limit |
| PATCH | `/budgets/{id}/categories/{category_id}` | update a category (requires `version`) |
| DELETE | `/budgets/{id}/categories/{category_id}` | delete a category |
| POST | `/budgets/{id}/expenses` | add an expense |
| GET | `/budgets/{id}/expenses` | list expenses (filters `category_id`, `user_id`) |
| PATCH | `/budgets/{id}/expenses/{expense_id}` | update an expense (requires `version`) |
| DELETE | `/budgets/{id}/expenses/{expense_id}` | delete an expense |
| GET | `/budgets/{id}/balance` | current balance |
| GET | `/budgets/{id}/report` | breakdown by category and by member |
| GET | `/budgets/{id}/audit` | change log |

## Examples

### Create a budget

`POST /budgets`

```json
{
  "name": "December 2026",
  "period_start": "2026-12-01",
  "period_end": "2026-12-31",
  "total_limit": "30000.00",
  "currency": "UAH"
}
```

`family_id` is not sent in the body; it is taken from the token.

Response `201`: the same fields plus `id`, `family_id`, `version: 1`, `created_at`.

### Add an expense

`POST /budgets/{id}/expenses`

```json
{
  "category_id": "7b0c2f4e-1d7a-4c55-9a51-0f4b8c2d9e11",
  "amount": "450.50",
  "description": "Groceries",
  "spent_at": "2026-12-10T14:30:00Z"
}
```

`user_id` is taken from the token.

### Balance (used by shopping-service)

`GET /budgets/{id}/balance`

```json
{
  "budget_id": "3f9a1c2b-8e4d-4f6a-b7c1-2d5e9a0b4c33",
  "currency": "UAH",
  "total_limit": "30000.00",
  "spent": "24500.00",
  "remaining": "5500.00",
  "used_percent": 81.7
}
```

## Errors

| Code | When |
|------|------|
| 401 | missing or invalid token |
| 403 | the user's role doesn't allow the action |
| 404 | not found (or belongs to another family) |
| 409 | `version` is stale: someone else already changed the record |
| 422 | invalid request data |

An expense over the limit is **not rejected**: the money is already spent and has to be recorded. Instead, a limit-exceeded event is published.
