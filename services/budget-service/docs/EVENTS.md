# RabbitMQ events

> A proposal that still needs to be agreed with the authors of the other services. The publishing code isn't written yet.

One shared `topic` exchange, `smartfamily.events`. The routing key equals the event name. Messages are JSON.

## Common envelope

```json
{
  "event": "expense_added",
  "event_id": "c1a7e0d2-5b3f-4a8e-9d61-7f2c4b0a8e15",
  "occurred_at": "2026-12-10T14:30:05Z",
  "data": {}
}
```

## Published by budget-service

### `expense_added`
After an expense is added.

```json
{
  "family_id": "…",
  "budget_id": "…",
  "expense_id": "…",
  "user_id": "…",
  "category_id": "…",
  "amount": "450.50",
  "currency": "UAH"
}
```

### `budget_limit_warning`
When spending first reaches 80% of a limit, either the total limit or a category limit.

```json
{
  "family_id": "…",
  "budget_id": "…",
  "category_id": null,
  "limit": "30000.00",
  "spent": "24500.00",
  "currency": "UAH"
}
```

`category_id: null` means the total limit.

### `budget_limit_exceeded`
When spending goes over a limit. Same fields as `budget_limit_warning`.

## Consumed by budget-service

Nothing is required for the MVP: `user_id` and `family_id` already come in the JWT. The `user_created` and `family_joined` events from `user-service` can be added later, for example to create a default budget for a new family.
