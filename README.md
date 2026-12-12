# SmartFamily — гайд для команды (что делать и как работать с Git)

База проекта и `shopping-service` уже подняты и лежат в репозитории. Ниже — план, как развернуть проект у себя, поднять свои сервисы и не сломать друг другу код.

---

## 1. Старт: скачайте проект и проверьте запуск

Заранее должны быть установлены **Git** и **Docker Desktop** (запустите его перед стартом).

1. Склонируйте репозиторий:
   ```bash
   git clone https://github.com/delise-dev/smartfamily.git
   cd smartfamily
   ```
2. Создайте локальный `.env` из шаблона:
   ```bash
   cp .env.example .env
   ```
   *(или просто скопируйте файл `.env.example` руками и переименуйте в `.env`)*
3. Поднимите проект и проверьте, что всё живое:
   ```bash
   docker compose up --build
   ```
4. Откройте в браузере `http://localhost:8003/health` — должен вернуться JSON:
   ```json
   {"status": "ok", "service": "shopping-service"}
   ```
   Остановить контейнеры: `Ctrl + C`.

---

## 2. Ваша задача: сделайте свои сервисы

Как готовый шаблон берите папку `services/shopping-service/` — делайте по аналогии с ней.

**Что нужно сделать каждому для своего сервиса (`user-service` и `budget-service`):**
1. Создать папку внутри `services/`:
   - `services/user-service/` — внешний порт **`8001`**
   - `services/budget-service/` — внешний порт **`8002`**
   - `services/shopping-service/` — внешний порт **`8003`** *(уже готов)*
2. Положить внутрь минимальный каркас:
   - `Dockerfile`
   - `requirements.txt`
   - `main.py` с рабочим эндпоинтом `/health` (и дальше — ваша бизнес-логика и эндпоинты).
3. Добавить в общий `docker-compose.yml` **свой сервис** и **свою отдельную БД PostgreSQL** (у каждого микросервиса своя изолированная база).
   - *Важно по портам:* внутри контейнеров FastAPI везде может висеть на `8000`, но наружу пробрасываем разные порты (`8001:8000`, `8002:8000`, `8003:8000`). Если пробрасываете наружу порты Postgres — тоже берите разные (например, `5432`, `5433`, `5434`), чтобы Docker не ругался на конфликт.
4. Все новые переменные окружения для вашей БД (типа `USER_DB_USER`, `BUDGET_DB_PASSWORD`) прописать у себя в `.env` и **обязательно продублировать с заглушками в `.env.example`**.

## Архитектура системы

```mermaid
flowchart TB
    subgraph External["External Access"]
        CLIENT(["Clients / Telegram Bot<br/>HTTP REST API"])
        DEV(["Developer / Admin<br/>Web Browser"])
    end

    subgraph Docker["Docker Host — network: smartfamily-net (bridge)"]
        subgraph Services["Microservices Layer (Python / FastAPI)"]
            US["user-service<br/>FastAPI<br/>8001 → 8000"]
            BS["budget-service<br/>FastAPI + Alembic<br/>8002 → 8000"]
            SS["shopping-service<br/>FastAPI<br/>8003 → 8000"]
        end

        subgraph DBs["Isolated Databases (Database per Service)"]
            UDB[("user-db<br/>PostgreSQL 16<br/>:5432 | vol: user_db_data")]
            BDB[("budget-db<br/>PostgreSQL 16<br/>:5432 | vol: budget_db_data")]
            SDB[("shopping-db<br/>PostgreSQL 16<br/>:5432 | vol: shopping_db_data")]
        end

        subgraph Broker["Event Bus / Message Broker"]
            RMQ[["rabbitmq<br/>RabbitMQ 4 Management<br/>AMQP :5672 | UI :15672"]]
        end

        subgraph Monitoring["Monitoring & Observability"]
            PROM["prometheus<br/>Prometheus<br/>9090 → 9090 | prometheus.yml"]
            GRAF["grafana<br/>Grafana<br/>3000 → 3000 | vol: grafana_data"]
        end
    end

    %% Client requests
    CLIENT -->|"REST :8001"| US
    CLIENT -->|"REST :8002"| BS
    CLIENT -->|"REST :8003"| SS

    %% Service to own DB
    US -->|"SQL :5432"| UDB
    BS -->|"SQL :5432"| BDB
    SS -->|"SQL :5432"| SDB

    %% Async events via RabbitMQ
    SS -->|"AMQP :5672<br/>item_purchased"| RMQ
    RMQ -->|"AMQP :5672<br/>consume expense"| BS
    US -.->|"AMQP :5672<br/>user events"| RMQ

    %% Metrics scraping & visualization
    PROM -.->|"Scrape /metrics :8000"| US
    PROM -.->|"Scrape /metrics :8000"| BS
    PROM -.->|"Scrape /metrics :8000"| SS
    GRAF -->|"PromQL<br/>http://prometheus:9090"| PROM

    %% Admin UIs
    DEV -->|"UI :3000"| GRAF
    DEV -->|"UI :9090"| PROM
    DEV -->|"UI :15672"| RMQ

    %% Styling (readable on both white report pages and dark GitHub theme)
    classDef client fill:#f3f4f6,stroke:#4b5563,stroke-width:2px,color:#111827
    classDef service fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a8a
    classDef db fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef broker fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#7c2d12
    classDef mon fill:#f3e8ff,stroke:#9333ea,stroke-width:2px,color:#581c87

    class CLIENT,DEV client
    class US,BS,SS service
    class UDB,BDB,SDB db
    class RMQ broker
    class PROM,GRAF mon
```

## 3. Работа с разными ветками (важно!)

**Главное правило:** напрямую в `main` никто не пушит. `main` — это стабильная ветка, где всё гарантированно собирается и работает. Каждый пилит свою часть в отдельной ветке, чтобы мы не перетёрли друг другу `docker-compose.yml` и код.

### Как начать работу
1. Подтяните свежую версию `main`:
   ```bash
   git checkout main
   git pull origin main
   ```
2. Создайте свою ветку и сразу переключитесь на неё:
   ```bash
   git checkout -b feat/user-service
   ```
   *(для сервиса бюджета — `feat/budget-service`; под новые фичи делайте ветки по такому же принципу, например `feat/budget-crud`)*

### Как залить готовый кусок в общий проект
1. Отправьте свою ветку на GitHub:
   ```bash
   git push -u origin feat/user-service
   ```
   *(в следующие разы в этой же ветке хватит просто `git push`)*
2. Зайдите в репозиторий на GitHub, нажмите **Compare & pull request** и создайте Pull Request в `main` — проверим, нет ли конфликтов, и вольём.

---

## 4. Как коммитить

Перед каждым коммитом проверяйте, что не прицепилось ничего лишнего:
```bash
git status
git add .
git commit -m "feat: init user-service"
```

### Формат коммитов (Conventional Commits)
Пишем коротко на английском с префиксом:
- `feat:` — новая функция или эндпоинт (`feat: add shopping list CRUD`)
- `fix:` — исправление бага (`fix: database connection string`)
- `chore:` — конфиги, Docker, зависимости, документация (`chore: add rabbitmq to docker-compose`)

---

## 5. Важное правило про `.env`

Файл `.env` добавлен в `.gitignore` и живёт **только на вашем компьютере**. Если вы добавили в него новые переменные для своего сервиса или базы — допишите их названия с пустыми/тестовыми заглушками в `.env.example`, чтобы проект не падал у остальных.

**Никогда не добавляйте `.env` в Git!!!**
