# User Service API

Swagger UI (`/docs`) is the full reference. Identifiers are UUIDs. Protected endpoints need `Authorization: Bearer <token>`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/register` | – | create an account (`email`, `password` ≥ 8 chars, `full_name`) |
| POST | `/auth/login` | – | `{email, password}` → `{access_token, token_type, expires_in}` |
| POST | `/auth/refresh` | token | a new token with the current family and role |
| GET | `/auth/oauth/{google\|facebook}` | – | redirect to the provider |
| GET | `/auth/oauth/{provider}/callback?code&state` | – | finish the login → token |
| GET | `/users/me` | token | profile, with `family_id` and `role` if in a family |
| PATCH | `/users/me` | token | `full_name`, `telegram_id` (`null` unlinks) |
| POST | `/users/me/password` | token | `{current_password, new_password}` → `204` |
| DELETE | `/users/me` | token | delete your account: body `{current_password}` (not needed for OAuth-only accounts) → `204`. You leave your family first; the only admin of a family with other members must promote someone else (`409`) |
| POST | `/families` | token | create a family, you become admin; answer has a **new token** |
| POST | `/families/join` | token | `{code}` → join as member; answer has a **new token** |
| GET | `/families/me` | member | the family with its members |
| GET | `/families/me/members` | member | members: `user_id`, `full_name`, `email`, `role` |
| POST | `/families/me/invites` | admin | a one-time invite code (valid 72 h) |
| PATCH | `/families/me/members/{user_id}` | admin | `{role}`; the last admin can't be demoted |
| DELETE | `/families/me/members/{user_id}` | admin / self | remove a member, or leave (the last person leaving deletes the family) |
| GET | `/health`, `/metrics` | – | health check, Prometheus |

## Status codes

`401` missing/invalid/expired token or wrong credentials (also a wrong password when deleting the account) · `403` not in a family / not an admin · `404` not found (also another family's member, unknown or used invite) · `409` email already registered, already in a family (also when two requests arrive at once), last admin, Telegram id taken · `422` invalid data or OAuth `state` · `501` OAuth provider not configured · `502` the OAuth provider failed.

## Typical flow

1. `POST /auth/register`, then `POST /auth/login` → token.
2. `POST /families` → family and a new token (now with `family_id`, `role: admin`).
3. `POST /families/me/invites` → code; the other person registers, logs in and calls `POST /families/join`.
4. Use the token on budget-service and shopping-service.
