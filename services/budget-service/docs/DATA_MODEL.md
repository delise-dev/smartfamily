# Data model

> `budgets`, `categories` and `expenses` exist (migration `0001`), `audit_log` too (migration `0002`). `planned_expenses` is still a draft.
>
> Deleting a budget deletes its categories and expenses (`ON DELETE CASCADE`). Deleting a category keeps its expenses and sets their `category_id` to null (`ON DELETE SET NULL`).

```
budgets ──┬──< categories ──< expenses
          ├──< expenses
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
| entity_type | VARCHAR(20) | `budget` / `category` / `expense` (checked by the database) |
| entity_id | UUID | |
| changes | JSONB | old and new values, see below |
| created_at | TIMESTAMPTZ | when (the start of the transaction) |

Index: `(budget_id, id)`, for `GET /budgets/{id}/audit`, newest first.

`changes` has one entry per field: `{"field": {"old": …, "new": …}}`.
- `create`: every field, `old` is `null`;
- `update`: only the fields that changed;
- `delete`: every field, `new` is `null`.

Fields logged: budgets `name`, `period_start`, `period_end`, `total_limit`, `currency`; categories `name`, `limit_amount`; expenses `amount`, `category_id`, `description`, `spent_at`, `user_id`. Values are in the same format as the API (money as `"450.50"`, times in UTC).

Changes made before migration `0002` were not logged.

## planned_expenses (if time allows)

| Column | Type | Description |
|--------|------|-------------|
| id | UUID, PK | |
| budget_id | UUID, FK → budgets | |
| category_id | UUID, FK → categories, NULL | |
| amount | NUMERIC(12,2) | |
| description | VARCHAR(255) | |
| due_date | DATE | next payment date |
| recurrence | VARCHAR(20) | `none` / `monthly` |
