# User Service

The identity service of the SmartFamily project: accounts, login, profiles, families and roles. It is the **only source of truth about users**; the other services keep just a `user_id` and read `family_id` / `role` from the JWT this service signs.

## Responsibilities

- registration and login with email and password (bcrypt), JWT access tokens;
- login with Google / Facebook (OAuth 2.0 authorization code flow);
- user profile (name, Telegram id for the bot), password change, account deletion (needs the password; leaves the family first);
- families: create a family (creator = admin), join with a one-time invite code, roles `admin` / `member`, remove members or leave;
- events to RabbitMQ (`user_created`, `family_created`, `family_joined`, `family_left`, `user_deleted`) and Prometheus metrics.

**Not responsible** for budgets or shopping lists. It never touches other services' databases.

## Running

From the repository root:

```bash
cp .env.example .env      # if you don't have a .env yet
docker compose up --build user-service
```

If you already have a `.env`, add the `USER_DB_*` and `JWT_SECRET` variables from `.env.example`. Migrations (Alembic) run when the container starts.

- Health: http://localhost:8001/health
- Swagger UI: http://localhost:8001/docs (use **Authorize** with the token from `/auth/login`)
- Metrics: http://localhost:8001/metrics, Grafana dashboard "User service"

## Environment variables

| In `.env` | Inside the container | Purpose |
|---|---|---|
| `USER_DB_USER` / `_PASSWORD` / `_NAME` | `DB_USER` / `DB_PASSWORD` / `DB_NAME` | own PostgreSQL database |
| `RABBITMQ_USER` / `RABBITMQ_PASS` | `RABBITMQ_USER` / `RABBITMQ_PASSWORD` | broker; without `RABBITMQ_HOST` events are off |
| `JWT_SECRET` | `JWT_SECRET` | **required**; signs tokens (HS256). Same value in every service that checks tokens |
| `GOOGLE_CLIENT_ID` / `_SECRET`, `FACEBOOK_CLIENT_ID` / `_SECRET` | same | optional; without them `/auth/oauth/<provider>` answers `501` |
| (defaults) | `JWT_EXPIRE_MINUTES=60`, `BCRYPT_ROUNDS=12`, `INVITE_TTL_HOURS=72`, `OAUTH_REDIRECT_BASE=http://localhost:8001` | tunable |

## Token contract for the other services

HS256, signed with `JWT_SECRET`. Claims: `sub` (user_id, UUID), `family_id` (UUID), `role` (`admin` / `member`), `iat`, `exp`, `typ: "access"`. A user without a family gets a token **without** `family_id` and `role` (the other services should answer `401`/`403`). A user belongs to **one** family.

Roles are always read from the database here, but the other services trust the token until it expires (60 minutes), so after a role change call `POST /auth/refresh` to get a fresh token.

## Security notes

- passwords: bcrypt with a salt, at most 72 bytes (longer ones are refused, not silently cut), never returned or logged;
- login: the same `401` and the same time for "no such user" and "wrong password";
- OAuth: signed 10-minute `state`; an account with the same email is **not** linked automatically (account-takeover protection);
- invite codes: random, one-time, expire; unknown / used / expired codes look the same;
- another family's data always looks like `404`;
- not done (out of scope, normally the gateway's job): rate limiting of `/auth/login`, HTTPS, refresh-token rotation, email verification.

## Tests

```bash
cd services/user-service
pip install -r requirements-dev.txt
DB_USER=user_service DB_PASSWORD=user_pass DB_NAME=user_db JWT_SECRET=anything pytest
```

Needs PostgreSQL (e.g. `docker compose up -d user-db` with the port published). Tests use a separate `<DB_NAME>_test` database migrated with Alembic. Google/Facebook calls are replaced by fakes: real OAuth needs your own client ids. CI: `.github/workflows/user-service.yml`.

See [API.md](docs/API.md) and [EVENTS.md](docs/EVENTS.md).
