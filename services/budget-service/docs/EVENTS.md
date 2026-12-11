# RabbitMQ events

> Implemented in budget-service (stage 6). The format is still open to change: tell us what the other services need (see [ROADMAP.md](ROADMAP.md#to-agree-with-the-team)).

One shared `topic` exchange, `smartfamily.events` (durable). The routing key equals the event name. Messages are JSON, persistent, with `message_id` = `event_id` and `type` = the event name.

To receive events, declare your own queue and bind it to the exchange, with the event name as the binding key (or `#` for all of them). budget-service declares only the exchange, so events published while no queue is bound are dropped by RabbitMQ.

Delivery is **at most once**: if budget-service stops while events are still queued inside it, they can be lost. Use `event_id` to skip duplicates anyway.

## Common envelope

`occurred_at` is in UTC. Money is a string with 2 decimal places, as in the API.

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
After an expense is added (not when one is changed). `category_id` can be `null`.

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
When an added or changed expense makes spending reach 80% of a limit, either the total limit or a category limit. Sent once per crossing: further expenses above 80% don't repeat it. If spending later drops below 80% (an expense is deleted or reduced) and crosses again, it is sent again. Changing a limit itself sends nothing.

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
When spending goes over a limit (above 100%; exactly 100% is not over). Same fields and the same "once per crossing" rule as `budget_limit_warning`. If one expense jumps past both 80% and 100%, only `budget_limit_exceeded` is sent.

One expense can produce several events: `expense_added`, then a crossing of the total limit and/or of its category's limit.

## Consumed by budget-service

Nothing is required for the MVP: `user_id` and `family_id` already come in the JWT. The `user_created` and `family_joined` events from `user-service` can be added later, for example to create a default budget for a new family.
