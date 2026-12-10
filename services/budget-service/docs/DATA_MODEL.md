# Data model

> A draft schema for the `budget_db` database. The tables don't exist yet.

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
| currency | CHAR(3) | e.g. `UAH` |
| version | INTEGER | for optimistic locking, starts at 1 |
| created_by | UUID | `user_id` |
| created_at, updated_at | TIMESTAMPTZ | |

## categories

| Column | Type | Description |
|--------|------|-------------|
| id | UUID, PK | |
| budget_id | UUID, FK → budgets | |
| name | VARCHAR(100) | unique within a budget |
| limit_amount | NUMERIC(12,2) | category limit |
| version | INTEGER | |

## expenses

| Column | Type | Description |
|--------|------|-------------|
| id | UUID, PK | |
| budget_id | UUID, FK → budgets | |
| category_id | UUID, FK → categories, NULL | an expense may have no category |
| user_id | UUID | who spent the money |
| amount | NUMERIC(12,2) | greater than 0 |
| description | VARCHAR(255) | |
| spent_at | TIMESTAMPTZ | when the money was spent |
| version | INTEGER | |
| created_at, updated_at | TIMESTAMPTZ | |

## audit_log

Append-only: rows are never updated or deleted.

| Column | Type | Description |
|--------|------|-------------|
| id | BIGSERIAL, PK | |
| budget_id | UUID | no FK, so the history survives budget deletion |
| user_id | UUID | who |
| action | VARCHAR(20) | `create` / `update` / `delete` |
| entity_type | VARCHAR(20) | `budget` / `category` / `expense` |
| entity_id | UUID | |
| changes | JSONB | old and new values |
| created_at | TIMESTAMPTZ | when |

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
