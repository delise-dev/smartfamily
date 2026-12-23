# Roadmap

## Stages

- [x] **0. Skeleton:** service folder, Dockerfile, `/health`, database in docker-compose, documentation
- [x] **1. Database:** SQLAlchemy, models, migrations (Alembic)
- [x] **2. Budgets and categories:** CRUD, version check (`409`)
- [x] **3. Expenses:** CRUD, `/balance`, `/report`
- [x] **4. Authorization:** JWT validation, access to own family only
- [x] **5. Audit:** recording changes, `/audit`
- [x] **6. Events:** publishing to RabbitMQ
- [x] **7. Monitoring:** `/metrics` for Prometheus
- [x] **8. Tests** (pytest)
- [x] **9. If possible:** planned and recurring (monthly) expenses

## To agree with the team

**With the user-service author (agreed and implemented):** JWT signed with HS256 and a shared `JWT_SECRET`; claims `sub` (= `user_id`), `family_id`, `role` (`admin` / `member`), `typ` (`access`), `exp`. Identifiers are UUIDs, and a user belongs to at most one family.

**With the shopping-service author:**
1. Are the fields in the [`/balance`](API.md#balance-used-by-shopping-service) response enough?
2. Which token will it use to call the budget service? Forwarding the user's token is simplest. Background jobs (the scheduler) need a separate approach.
3. Which of our [events](EVENTS.md) does it need for Telegram notifications?
4. Should buying an item automatically create an expense? shopping-service already publishes `item_purchased`, but without a `user_id`, and we don't consume it.
5. Its `family_id` is an integer, while user-service and budget-service use UUIDs, so its lists can't be matched to a family's budget. It needs to switch to the `family_id` from the JWT.
