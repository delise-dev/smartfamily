# API

> Implemented: everything marked ✅ below. The rest is a draft contract. For implemented endpoints the source of truth is Swagger UI: http://localhost:8002/docs

Base URL: `http://localhost:8002` from outside, `http://budget-service:8000` from other containers.

## Authorization

All endpoints except `/health` and `/metrics` require the header `Authorization: Bearer <access_token>`, with a token from user-service:

1. In user-service (http://localhost:8001/docs): `POST /auth/register`, then `POST /auth/login`.
2. `POST /families` (or `POST /families/join` with an invite code). The response contains a **new** token that includes the family; use that one.
3. In our Swagger UI, click **Authorize** and paste the token.

The user and the family always come from the token, never from the request body. Every family member may view and change everything in the family's budgets; the role (`admin` / `member`) makes no difference here yet.

- `401`: no token, or it is invalid or expired, or the user has left this family since the token was issued. Log in again, or get a new one with user-service's `POST /auth/refresh` before it expires.
- `403`: the token is valid, but its user has no family.

We check the token ourselves, without calling user-service. When a member leaves a family or is removed, user-service sends the `family_left` event; from then on, every token of that member for that family issued before they left gets `401` (`"You are no longer a member of this family. Log in again."`). A token issued after they rejoin works as usual. See [EVENTS.md](EVENTS.md#consumed-by-budget-service).

## Endpoints

| Method | Path | What it does |
|--------|------|--------------|
| GET | `/health` ✅ | `200` if the service and its database work, `503` if the database is unreachable |
| GET | `/metrics` ✅ | Prometheus metrics (not shown in Swagger UI; see [ARCHITECTURE.md](ARCHITECTURE.md#monitoring)) |
| POST | `/budgets` ✅ | create a budget |
| GET | `/budgets` ✅ | list the family's budgets (`?active=true`: period includes today, `?active=false`: the others) |
| GET | `/budgets/{id}` ✅ | one budget with its categories |
| PATCH | `/budgets/{id}` ✅ | update a budget (requires `version`) |
| DELETE | `/budgets/{id}` ✅ | delete a budget with its categories and expenses |
| POST | `/budgets/{id}/categories` ✅ | add a category with a limit |
| PATCH | `/budgets/{id}/categories/{category_id}` ✅ | update a category (requires `version`) |
| DELETE | `/budgets/{id}/categories/{category_id}` ✅ | delete a category (its expenses stay, without a category) |
| POST | `/budgets/{id}/expenses` ✅ | add an expense |
| GET | `/budgets/{id}/expenses` ✅ | list expenses, newest first (filters `category_id`, `user_id`; paging `limit` ≤ 500, default 100, and `offset`) |
| PATCH | `/budgets/{id}/expenses/{expense_id}` ✅ | update an expense (requires `version`) |
| DELETE | `/budgets/{id}/expenses/{expense_id}` ✅ | delete an expense |
| GET | `/budgets/{id}/balance` ✅ | current balance |
| GET | `/budgets/{id}/report` ✅ | breakdown by category and by member |
| POST | `/budgets/{id}/planned-expenses` ✅ | plan a future expense |
| GET | `/budgets/{id}/planned-expenses` ✅ | list, soonest first (filters `status`, `category_id`) |
| PATCH | `/budgets/{id}/planned-expenses/{planned_id}` ✅ | update (requires `version`; only while `planned`) |
| DELETE | `/budgets/{id}/planned-expenses/{planned_id}` ✅ | delete (a paid one keeps its expense) |
| POST | `/budgets/{id}/planned-expenses/{planned_id}/pay` ✅ | record it as a real expense |
| POST | `/budgets/{id}/planned-expenses/{planned_id}/skip` ✅ | not needed this time |
| POST | `/budgets/{id}/planned-expenses/carry-over` ✅ | continue another budget's monthly planned expenses here |
| GET | `/budgets/{id}/audit` ✅ | change log, newest first (paging `limit` ≤ 500, default 100, and `offset`); still readable after the budget is deleted |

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

`currency` is optional, default `UAH`. Money can be sent as a string or a number, with at most 2 decimal places. It is always returned as a string: `"30000.00"`.

Response `201`: the same fields plus `id`, `family_id`, `version: 1`, `created_by`, `created_at`, `updated_at`.

### Update a budget

`PATCH /budgets/{id}`. Send `version` and only the fields to change:

```json
{ "version": 1, "total_limit": "32000.00" }
```

Response `200` with `version: 2`. If `version` is no longer current:

```json
{ "detail": "The record was changed by someone else. Reload it and try again.", "current_version": 2 }
```

Categories are updated the same way. Category names are unique within a budget (`409` otherwise).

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

- Only `amount` is required.
- `category_id` must be a category of the same budget (`422` otherwise); without it, the expense has no category.
- `spent_at` defaults to now. A time without a timezone is taken as UTC, and times are always returned in UTC.
- Any family member can edit or delete any expense of the family.

### Update an expense

`PATCH /budgets/{id}/expenses/{expense_id}`. As with budgets, send `version` and the fields to change. For expenses, `null` is allowed in two fields:

```json
{ "version": 2, "category_id": null, "description": null }
```

This removes the category and clears the description. `null` in `amount` or `spent_at` is a `422`.

### Balance (used by shopping-service)

`GET /budgets/{id}/balance`

```json
{
  "budget_id": "3f9a1c2b-8e4d-4f6a-b7c1-2d5e9a0b4c33",
  "currency": "UAH",
  "total_limit": "30000.00",
  "spent": "24500.00",
  "remaining": "5500.00",
  "used_percent": 81.7,
  "planned": "3000.00",
  "remaining_after_planned": "2500.00"
}
```

Over the limit, `remaining` is negative and `used_percent` is above 100. `planned` is the sum of [planned expenses](#planned-expenses) not yet paid or skipped; they are not part of `spent`.

### Report

`GET /budgets/{id}/report`

```json
{
  "budget_id": "3f9a1c2b-8e4d-4f6a-b7c1-2d5e9a0b4c33",
  "name": "December 2026",
  "period_start": "2026-12-01",
  "period_end": "2026-12-31",
  "currency": "UAH",
  "total": { "...": "the same fields as /balance" },
  "by_category": [
    { "category_id": "…", "name": "Groceries", "limit_amount": "12000.00",
      "spent": "450.50", "remaining": "11549.50", "used_percent": 3.8, "planned": "0.00" },
    { "category_id": "…", "name": "Transport", "limit_amount": "3000.00",
      "spent": "3300.00", "remaining": "-300.00", "used_percent": 110.0, "planned": "0.00" }
  ],
  "uncategorized_spent": "20.00",
  "uncategorized_planned": "0.00",
  "by_member": [
    { "user_id": "…", "spent": "3650.50", "expense_count": 2, "share_percent": 96.8 },
    { "user_id": "…", "spent": "120.00", "expense_count": 2, "share_percent": 3.2 }
  ]
}
```

- `by_category`: every category, including unused ones, sorted by name. Categories plus `uncategorized_spent` add up to `total.spent`.
- `by_member`: only members with expenses, biggest spender first. `share_percent` is their share of everything spent.
- Members are identified by `user_id` only; names live in user-service.

### Audit log

`GET /budgets/{id}/audit`

```json
[
  {
    "id": 42,
    "budget_id": "3f9a1c2b-8e4d-4f6a-b7c1-2d5e9a0b4c33",
    "user_id": "00000000-0000-0000-0000-000000000001",
    "action": "update",
    "entity_type": "expense",
    "entity_id": "c51e6a0d-2b7f-4e8a-9d3c-1f0e7b6a5d42",
    "changes": {
      "amount": { "old": "450.50", "new": "405.50" },
      "category_id": { "old": "7b0c2f4e-1d7a-4c55-9a51-0f4b8c2d9e11", "new": null }
    },
    "created_at": "2026-12-11T09:15:02.481Z"
  }
]
```

- `action`: `create`, `update` or `delete`; `entity_type`: `budget`, `category`, `expense` or `planned_expense`.
- `changes`: on `update`, only the fields that changed; on `create` and `delete`, every field (with `old` or `new` set to `null`). See [DATA_MODEL.md](DATA_MODEL.md#audit_log).
- After a budget is deleted, its history can still be read by the same family. Other families get `404`.

### Planned expenses

Future expenses of a budget, e.g. rent or a planned purchase. Any family member can add, change, pay, skip or delete them; changes need `version` (`409` if stale) and are in the audit log.

`POST /budgets/{id}/planned-expenses`

```json
{
  "description": "Rent",
  "amount": "8000.00",
  "due_date": "2026-12-05",
  "category_id": null,
  "recurrence": "monthly"
}
```

- `description`, `amount` and `due_date` are required. `due_date` must be within the budget period (`422` otherwise).
- `recurrence`: `none` (default) or `monthly`.
- The response adds `id`, `budget_id`, `status: "planned"`, `expense_id: null`, `created_by`, `version`, `created_at`, `updated_at`.
- Only a `planned` one can be changed with PATCH; a `paid` or `skipped` one gets `409`. `null` is allowed only for `category_id`.

**Pay:** `POST /budgets/{id}/planned-expenses/{planned_id}/pay`

```json
{ "version": 1, "amount": "8150.00", "spent_at": "2026-12-04T10:00:00Z" }
```

Only `version` is required; `amount` defaults to the planned amount and `spent_at` to now. This creates a normal expense (with the planned description and category, and the payer as `user_id`), so `expense_added` and limit events are published as usual. The planned expense becomes `paid` and links the expense in `expense_id`. Both happen together, or not at all. Response:

```json
{ "planned_expense": { "...": "status paid" }, "expense": { "...": "the new expense" }, "next": null }
```

**Skip:** `POST .../{planned_id}/skip` with `{ "version": 1 }` marks it `skipped` without an expense; `expense` in the response is `null`.

**Monthly:** paying or skipping a `monthly` one also plans the same expense one month later (the 31st becomes the last day of a shorter month) and returns it in `next`, if that date is still within the budget period. Otherwise `next` is `null`.

**Carry-over:** `POST /budgets/{id}/planned-expenses/carry-over` with `{ "from_budget_id": "<last month's budget>" }` continues that budget's monthly planned expenses in this one: each one (by description and category name) from its latest date to the first monthly date within this budget's period. The category is matched by name; with no such category here, it is `null`. Returns `201` with the ones added. Safe to call again: nothing is added twice.

## Errors

| Code | When |
|------|------|
| 401 | missing or invalid token, or issued before the user left the family |
| 403 | the user has no family yet |
| 404 | not found (or belongs to another family) |
| 409 | `version` is stale (someone else already changed the record), or a category name is taken |
| 422 | invalid request data, e.g. `period_end` before `period_start`, `null` in a PATCH field that can't be empty, a category from another budget |
| 503 | the budget database is unreachable; try again later (`Retry-After: 5`) |

An expense over the limit is **not rejected**: the money is already spent and has to be recorded. Instead, a `budget_limit_exceeded` [event](EVENTS.md) is published.
