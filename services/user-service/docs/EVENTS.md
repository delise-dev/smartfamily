# RabbitMQ events

Published to the shared `topic` exchange `smartfamily.events` (durable); the routing key is the event name. Same envelope and rules as [budget-service](../../budget-service/docs/EVENTS.md): at most once, use `event_id` to skip duplicates, bind your own queue to receive them. **Only ids and names travel here, never emails or secrets.**

```json
{ "event": "user_created", "event_id": "…", "occurred_at": "2026-12-18T10:00:00Z", "data": {} }
```

| Event | When | `data` |
|---|---|---|
| `user_created` | an account is created (password or OAuth) | `user_id`, `full_name` |
| `family_created` | `POST /families` | `family_id`, `name`, `created_by` |
| `family_joined` | a user joins with an invite | `family_id`, `user_id`, `role` |
| `family_left` | a member is removed or leaves | `family_id`, `user_id`, `family_deleted` (true if it was the last member) |

For budget-service: `family_created` is the moment to create a default budget (as its ROADMAP suggests); `family_left` / `family_deleted` can be used to clean up. Nothing is consumed by user-service.
