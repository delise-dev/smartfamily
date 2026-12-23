# Data model

> All tables exist: `budgets`, `categories` and `expenses` (migration `0001`), `audit_log` (`0002`), `planned_expenses` (`0003`), `family_departures` (`0004`).
>
> Deleting a budget deletes its categories, expenses and planned expenses (`ON DELETE CASCADE`). Deleting a category keeps its expenses and planned expenses and sets their `category_id` to null (`ON DELETE SET NULL`).

```
budgets ──┬──< categories ──< expenses, planned_expenses
          ├──< expenses ──< planned_expenses (expense_id, when paid)
          ├──< planned_expenses
          └──< audit_log
```

`family_id` and `user_id` are identifiers from `user-service`. There are no foreign keys on them, because that database is not accessible to us.

## budgets

| Column | Type | Description |
|--------|------|-------------|
| id | UUID, PK | |
| family_id | UUID | owning family |
| name | VARCHAR(100) | |
| period_start | DATE | |
| period_end | DATE | not before `period_start` |
| total_limit | NUMERIC(12,2) | greater than 0 |
| currency | VARCHAR(3) | e.g. `UAH`; three capital letters, checked by the API |
| version | INTEGER | for optimistic locking, starts at 1 |
| created_by | UUID | `user_id` |
| created_at, updated_at | TIMESTAMPTZ | |

## categories

| Column | Type | Description |
|--------|------|-------------|
| id | UUID, PK | |
| budget_id | UUID, FK → budgets | |
| name | VARCHAR(100) | unique within a budget |
| limit_amount | NUMERIC(12,2) | category limit, greater than 0 |
| version | INTEGER | |

## expenses

| Column | Type | Description |
|--------|------|-------------|
| id | UUID, PK | |
| budget_id | UUID, FK → budgets | |
| category_id | UUID, FK → categories, NULL | an expense may have no category |
| user_id | UUID | who spent the money |
| amount | NUMERIC(12,2) | greater than 0 |
| description | VARCHAR(255), NULL | |
| spent_at | TIMESTAMPTZ | when the money was spent |
| version | INTEGER | |
| created_at, updated_at | TIMESTAMPTZ | |

## audit_log

Append-only: rows are never updated or deleted. Written in the same transaction as the change it describes.

| Column | Type | Description |
|--------|------|-------------|
| id | BIGSERIAL, PK | also gives the order of changes |
| family_id | UUID | the budget's family; lets that family read the history after the budget is deleted |
| budget_id | UUID | no FK, so the history survives budget deletion |
| user_id | UUID | who |
| action | VARCHAR(20) | `create` / `update` / `delete` (checked by the database) |
| entity_type | VARCHAR(20) | `budget` / `category` / `expense` / `planned_expense` (checked by the database) |
| entity_id | UUID | |
| changes | JSONB | old and new values, see below |
| created_at | TIMESTAMPTZ | when (the start of the transaction) |

Index: `(budget_id, id)`, for `GET /budgets/{id}/audit`, newest first.

`changes` has one entry per field: `{"field": {"old": …, "new": …}}`.
- `create`: every field, `old` is `null`;
- `update`: only the fields that changed;
- `delete`: every field, `new` is `null`.

Fields logged: budgets `name`, `period_start`, `period_end`, `total_limit`, `currency`; categories `name`, `limit_amount`; expenses `amount`, `category_id`, `description`, `spent_at`, `user_id`; planned expenses `description`, `amount`, `due_date`, `category_id`, `recurrence`, `status`, `expense_id`. Values are in the same format as the API (money as `"450.50"`, times in UTC).

Changes made before migration `0002` were not logged.

## planned_expenses

One row is one planned payment. A monthly one gets a new row for the next month when it is paid or skipped.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID, PK | |
| budget_id | UUID, FK → budgets | `ON DELETE CASCADE` |
| category_id | UUID, FK → categories, NULL | `ON DELETE SET NULL` |
| description | VARCHAR(255) | e.g. `Rent` |
| amount | NUMERIC(12,2) | greater than 0 |
| due_date | DATE | within the budget period (checked by the API) |
| recurrence | VARCHAR(20) | `none` / `monthly` |
| status | VARCHAR(20) | `planned` / `paid` / `skipped` |
| expense_id | UUID, FK → expenses, NULL | the expense created when paid; `ON DELETE SET NULL` |
| created_by | UUID | `user_id` |
| version | INTEGER | optimistic locking |
| created_at, updated_at | TIMESTAMPTZ | |

Index on `(budget_id, due_date)` for the list, which is sorted by date.

## family_departures

Members who left a family, from the `family_left` event of user-service. A token for that family issued at or before `left_at` is rejected with `401` (see `app/auth.py`). Not linked to the other tables.

| Column | Type | Description |
|--------|------|-------------|
| user_id | UUID, PK | the member who left or was removed |
| family_id | UUID, PK | the family they left |
| left_at | TIMESTAMPTZ | when they left (`occurred_at` of the event); the latest one if they left more than once |

Rows older than a day are deleted when the next departure is saved: by then every token issued before them has expired.
