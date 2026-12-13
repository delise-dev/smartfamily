# Roadmap

## Stages

- [x] **0. Skeleton:** service folder, Dockerfile, `/health`, database in docker-compose, documentation
- [x] **1. Database:** SQLAlchemy, models, migrations (Alembic)
- [x] **2. Budgets and categories:** CRUD, version check (`409`)
- [x] **3. Expenses:** CRUD, `/balance`, `/report`
- [ ] **4. Authorization:** JWT validation, access to own family only
- [x] **5. Audit:** recording changes, `/audit`
- [x] **6. Events:** publishing to RabbitMQ
- [x] **7. Monitoring:** `/metrics` for Prometheus
- [x] **8. Tests** (pytest)
- [x] **9. If possible:** planned and recurring (monthly) expenses

Until stage 4 is done, `user_id` and `family_id` come from a test stub (`app/auth.py`, the `X-User-Id` / `X-Family-Id` headers), so we don't have to wait for `user-service`.

## To agree with the team

**With the user-service author:**
1. What goes into the JWT? Proposal: `sub` (= `user_id`), `family_id`, `role` (`admin` / `member`), `exp`.
2. Which signing algorithm? Proposal: HS256 with a shared `JWT_SECRET` in `.env`.
3. Can a user belong to several families? If so, a single `family_id` in the token is not enough.
4. Are identifiers UUIDs?

**With the shopping-service author:**
1. Are the fields in the [`/balance`](API.md#balance-used-by-shopping-service) response enough?
2. Which token will it use to call the budget service? Forwarding the user's token is simplest. Background jobs (the scheduler) need a separate approach.
3. Which of our [events](EVENTS.md) does it need for Telegram notifications?
4. Should buying an item automatically create an expense?
