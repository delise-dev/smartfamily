# RabbitMQ events

> Implemented in budget-service (stage 6). The format is still open to change: tell us what the other services need (see [ROADMAP.md](ROADMAP.md#to-agree-with-the-team)).

One shared `topic` exchange, `smartfamily.events` (durable). The routing key equals the event name. Messages are JSON, persistent, with `message_id` = `event_id` and `type` = the event name.

To receive events, declare your own durable queue, named after your service, and bind it to the exchange with the event name as the binding key (or `#` for all of them). Every service gets its own copy of an event. Events published while no queue is bound to their key are dropped by RabbitMQ. budget-service does this itself for the events it consumes; see [Consumed by budget-service](#consumed-by-budget-service).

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

Implemented in `app/consumer.py`.

| RabbitMQ object | Name | Notes |
|-----------------|------|-------|
| Queue | `budget-service.events` | durable, bound to `smartfamily.events` with the keys below; one message at a time (prefetch 1) |
| Dead-letter queue | `budget-service.dead` | durable; messages that can't be handled end up here for a developer to look at |

| Event | From | What budget-service does |
|-------|------|--------------------------|
| `family_left` (always) | user-service | The departure is saved in `family_departures` with the event's `occurred_at`. From then on, that member's tokens for that family issued at or before that time get `401`; a token from after rejoining works. Their past expenses stay. |
| `family_left` with `family_deleted: true` | user-service | Also: the last member left, so the family no longer exists. All its budgets are deleted, with their categories, expenses and planned expenses. Each deleted budget gets a `delete` row in the audit log, by the member who left. |

Both changes of one event are saved in one transaction. `occurred_at` (with a timezone) is required: without it the message is invalid. Events can arrive out of order; the latest departure is kept. Departures older than a day are deleted, because by then every token issued before them has expired.

`user_id` and `family_id` for requests still come from the JWT; no event is needed for that.

**Delivery is at least once.** A message is acknowledged only after the database change is committed. If the service crashes in between, RabbitMQ delivers it again, so every handler must be safe to run twice. Deleting a family's budgets is: the second run finds nothing.

**What happens to a message:**

| Situation | Result |
|-----------|--------|
| handled | acknowledged |
| an event without a handler | acknowledged and ignored |
| not JSON, or fields missing or invalid | rejected → `budget-service.dead` |
| the database is unreachable | not acknowledged; the consumer reconnects after a pause (1 s, 2 s … up to 30 s) and gets the message again |
| any other error (a bug) | rejected → `budget-service.dead`, logged with the traceback |

While budget-service is stopped, its events wait in `budget-service.events` and are handled when it starts again. Without `RABBITMQ_HOST` the consumer is off, like the publisher.

To look at dead messages: RabbitMQ management UI (http://localhost:15672) → Queues → `budget-service.dead` → Get messages. The `x-death` header says why a message was rejected.
