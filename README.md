**English** · [Українська](README.uk.md)

# SmartFamily

A shared family budget and shopping planner, built as three independent microservices. A
university project for the *Microservice Architecture* course.

Families, couples and flatmates usually plan purchases in one place (a chat, notes) and track
spending in another, so purchases get duplicated and the budget gets overspent. SmartFamily keeps
the budget, the spending and the shopping lists in one system that every family member can use.

| | |
|---|---|
| **Stack** | Python 3.12, FastAPI, PostgreSQL 16 (one database per service), RabbitMQ, Prometheus, Grafana, nginx, Docker Compose |
| **Principles** | High cohesion (one business area per service), low coupling (services talk only through APIs and events, never through each other's databases), secure by design (bcrypt, JWT, per-family data isolation) |
| **Runs** | locally, with one command; no public domain |

---

## Quick start

You need **Git** and **Docker Desktop** (start it first).

```bash
git clone https://github.com/delise-dev/smartfamily.git
cd smartfamily
cp .env.example .env          # local settings and passwords; never commit .env
docker compose up --build     # first start takes a few minutes
```

Wait until `docker compose ps` shows the services as `healthy`, then open:

| What | Address | Notes |
|------|---------|-------|
| **Web app** | http://localhost:8080 | start here |
| user-service API (Swagger) | http://localhost:8001/docs | accounts, login, families |
| budget-service API (Swagger) | http://localhost:8002/docs | budgets, expenses, reports |
| shopping-service API (Swagger) | http://localhost:8003/docs | shopping lists; demo page at http://localhost:8003 |
| RabbitMQ | http://localhost:15672 | login: `RABBITMQ_USER` / `RABBITMQ_PASS` from `.env` |
| Prometheus | http://localhost:9090 | |
| Grafana | http://localhost:3000 | login: `GRAFANA_USER` / `GRAFANA_PASSWORD` from `.env` |

Stop with `Ctrl + C` or `docker compose down`. To wipe all data and start clean:
`docker compose down -v` (deletes the databases).

### Try it in two minutes

1. Open http://localhost:8080, register, and create a family.
2. Create the first budget, for example 20 000 грн for this month, and add a category.
3. Add a few expenses. The balance, the category bars and "Хто скільки витратив" update immediately.
4. On **Сім'я**, create an invite code. In another browser (or a private window), register a second
   person and join with the code.
5. Add an expense as the second person. Within 30 seconds it appears on the first person's
   screen, and **Історія змін** shows who changed what.

### Using the API directly

1. In http://localhost:8001/docs: `POST /auth/register`, then `POST /auth/login`.
2. `POST /families` returns a **new** token that contains your family. Use this one from now on.
3. In http://localhost:8002/docs click **Authorize** and paste the token.

---

## What it does

| Service | Port | Owns | Main features |
|---------|------|------|---------------|
| [user-service](services/user-service/README.md) | 8001 | accounts, families, roles | registration and login (bcrypt, JWT), Google / Facebook login, profile, families with invite codes, roles admin / member |
| [budget-service](services/budget-service/README.md) | 8002 | budgets, categories, expenses, planned expenses, audit log | budget per period with a total limit and limits per category, expenses, balance and report (by category and by member), limit warnings, planned and monthly payments, conflict control with record versions, change history; deletes a family's budgets when the family is deleted (event from user-service) |
| shopping-service | 8003 | shopping lists and items | lists and items with prices and "purchased" status, list totals, suggestions based on past purchases, reminder times |
| [frontend](frontend/README.md) | 8080 | — | web app and API gateway: login, family, budget page with live refresh |

Every service checks the JWT itself with the shared `JWT_SECRET`; no service calls user-service
to check a token. Services refer to each other's data only by id (`user_id`, `family_id`).

This keeps the services independent when something fails:

- **user-service down:** budget-service keeps working, and so does the web app's budget page
  (it shows a banner; only member names and the Сім'я page are missing).
- **RabbitMQ down:** requests are just as fast; events wait inside the service and are sent when
  RabbitMQ is back.
- **A consumer down:** events for it wait in its durable queue and are handled when it starts.
- **A database down:** only its own service answers `503`; the others are not affected.

## Architecture

```mermaid
flowchart TB
    subgraph External["Clients"]
        WEB(["Browser<br/>web app"])
        DEV(["Developer<br/>Swagger, admin UIs"])
        BOT(["Telegram bot<br/>(planned)"])
    end

    subgraph Docker["Docker Compose — network smartfamily-net"]
        GW["frontend<br/>nginx gateway<br/>8080 → 80"]

        subgraph Services["Microservices (Python / FastAPI)"]
            US["user-service<br/>8001 → 8000"]
            BS["budget-service<br/>8002 → 8000"]
            SS["shopping-service<br/>8003 → 8000"]
        end

        subgraph DBs["Database per service"]
            UDB[("user-db<br/>PostgreSQL 16")]
            BDB[("budget-db<br/>PostgreSQL 16")]
            SDB[("shopping-db<br/>PostgreSQL 16")]
        end

        RMQ[["rabbitmq<br/>exchange smartfamily.events"]]

        subgraph Monitoring["Monitoring"]
            PROM["prometheus :9090"]
            GRAF["grafana :3000"]
        end
    end

    WEB -->|"HTTP :8080"| GW
    GW -->|"/api/user/"| US
    GW -->|"/api/budget/"| BS
    GW -->|"/api/shopping/"| SS
    DEV -->|"Swagger :8001-8003"| Services
    BOT -.->|"REST (planned)"| SS

    US --> UDB
    BS --> BDB
    SS --> SDB

    US -.->|"user_created, family_*"| RMQ
    BS -.->|"expense_added, budget_limit_*"| RMQ
    RMQ -.->|"family_left"| BS
    SS -.->|"item_purchased"| RMQ
    SS -.->|"GET /balance (planned)"| BS

    PROM -.->|"scrape /metrics"| Services
    GRAF -->|"PromQL"| PROM

    classDef client fill:#f3f4f6,stroke:#4b5563,stroke-width:2px,color:#111827
    classDef gateway fill:#ccfbf1,stroke:#0d9488,stroke-width:2px,color:#134e4a
    classDef service fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a8a
    classDef db fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef broker fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#7c2d12
    classDef mon fill:#f3e8ff,stroke:#9333ea,stroke-width:2px,color:#581c87

    class WEB,DEV,BOT client
    class GW gateway
    class US,BS,SS service
    class UDB,BDB,SDB db
    class RMQ broker
    class PROM,GRAF mon
```

Dashed lines are asynchronous connections or parts that are still planned.

### Events (RabbitMQ)

All services publish JSON events to one topic exchange, `smartfamily.events`; the routing key is
the event name. Publishing never blocks a request: if RabbitMQ is down, the request still succeeds.

A service that wants events declares its **own durable queue**, named after itself, and binds it
to the exchange with the event names it handles. Every service gets its own copy; events sent
while it is down wait in its queue. Messages are acknowledged only after they are handled, and
messages that can't be handled go to a separate dead-letter queue instead of blocking the others.

| Event | Published by | Consumed by | Details |
|-------|--------------|-------------|---------|
| `user_created`, `family_created`, `family_joined` | user-service | — | [EVENTS.md](services/user-service/docs/EVENTS.md) |
| `family_left` | user-service | **budget-service** (queue `budget-service.events`): the member's old tokens stop working at once; when the last member leaves, deletes the family's budgets | [EVENTS.md](services/budget-service/docs/EVENTS.md#consumed-by-budget-service) |
| `expense_added`, `budget_limit_warning` (80%), `budget_limit_exceeded` | budget-service | — | [EVENTS.md](services/budget-service/docs/EVENTS.md) |
| `item_purchased` | shopping-service | — | — |

### Monitoring

Every service exposes `/metrics`; Prometheus scrapes them every 15 s
([prometheus.yml](monitoring/prometheus.yml)). Grafana opens with ready dashboards for
user-service and budget-service.

---

## Development

### Repository layout

```
services/
  user-service/       accounts, families, JWT           (README, docs/)
  budget-service/     budgets, expenses, reports        (README, docs/)
  shopping-service/   shopping lists
frontend/             web app + nginx gateway           (README)
monitoring/           Prometheus config, Grafana dashboards
.github/workflows/    CI: tests per service
docker-compose.yml    everything that runs locally
.env.example          template for .env
```

### Running one service

```bash
docker compose up --build budget-service     # starts its database and RabbitMQ too
```

Each service runs on port `8000` inside its container and is published on its own port outside
(`8001`, `8002`, `8003`). Databases are not published.

### Tests and CI

- **budget-service** and **user-service**: pytest against a real PostgreSQL, in a separate
  `<name>_test` database, so your local data is safe. Commands are in each service's README.
- **shopping-service**: tests in `services/shopping-service/tests/`, not in CI yet.
- **CI** (GitHub Actions) runs on every pull request into `main`. The check named `test` is
  required for merging. Don't add a `paths:` filter to a workflow: a pull request that doesn't
  match it would wait forever for the required check.

### Git workflow

Nobody pushes to `main` directly; `main` must always build and run.

```bash
git checkout main && git pull origin main
git checkout -b feat/budget-reports          # one branch per feature
# ...work, commit...
git push -u origin feat/budget-reports
```

Then open a pull request into `main` on GitHub. Merge after the `test` check is green.

**Commit messages** follow [Conventional Commits](https://www.conventionalcommits.org/), short and
in English:

- `feat:` a new feature or endpoint (`feat: add shopping list CRUD`)
- `fix:` a bug fix (`fix: database connection string`)
- `chore:` config, Docker, dependencies (`chore: add rabbitmq to docker-compose`)
- `docs:` documentation only

### Environment variables

`.env` lives only on your computer and is in `.gitignore`. **Never commit `.env`.** When you add a
variable, also add it to `.env.example` with a placeholder value, or the project won't start for
everyone else. `JWT_SECRET` must be the same for every service.

### Adding a service

Use `services/budget-service/` or `services/user-service/` as the template:

1. Its own folder in `services/`, its own PostgreSQL database, the next free port.
2. `GET /health` (checks its database, returns 503 if it's down) and `GET /metrics`.
3. JWT check with the shared `JWT_SECRET`; `user_id` and `family_id` come from the token.
4. Add it to `docker-compose.yml`, `monitoring/prometheus.yml` and the gateway in
   `frontend/nginx.conf`.
5. A CI workflow in `.github/workflows/` with a job named `test` and no `paths:` filter.
