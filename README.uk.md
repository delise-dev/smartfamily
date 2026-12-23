[English](README.md) · **Українська**

# SmartFamily

Спільний сімейний бюджет і планування покупок, побудовані як три незалежні мікросервіси.
Навчальний проєкт з дисципліни *Мікросервісна архітектура*.

Сім'ї, пари та співмешканці зазвичай планують покупки в одному місці (месенджер, нотатки), а
витрати ведуть в іншому, тому покупки дублюються, а бюджет легко перевищити. SmartFamily об'єднує
бюджет, витрати та списки покупок в одній системі, доступній кожному учаснику родини.

| | |
|---|---|
| **Стек** | Python 3.12, FastAPI, PostgreSQL 16 (окрема база для кожного сервісу), RabbitMQ, Prometheus, Grafana, nginx, Docker Compose |
| **Принципи** | High cohesion (кожен сервіс відповідає за одну предметну область), low coupling (сервіси спілкуються лише через API та події, ніколи через чужі бази), secure by design (bcrypt, JWT, ізоляція даних між сім'ями) |
| **Запуск** | локально, однією командою; публічного домену немає |

---

## Швидкий старт

Потрібні **Git** і **Docker Desktop** (запустіть його заздалегідь).

```bash
git clone https://github.com/delise-dev/smartfamily.git
cd smartfamily
cp .env.example .env          # локальні налаштування й паролі; .env ніколи не комітимо
docker compose up --build     # перший запуск триває кілька хвилин
```

Зачекайте, поки `docker compose ps` покаже сервіси як `healthy`, і відкрийте:

| Що | Адреса | Примітка |
|----|--------|----------|
| **Веб-застосунок** | http://localhost:8080 | почніть звідси |
| API user-service (Swagger) | http://localhost:8001/docs | акаунти, вхід, сім'ї |
| API budget-service (Swagger) | http://localhost:8002/docs | бюджети, витрати, звіти |
| API shopping-service (Swagger) | http://localhost:8003/docs | списки покупок; демо-сторінка на http://localhost:8003 |
| RabbitMQ | http://localhost:15672 | вхід: `RABBITMQ_USER` / `RABBITMQ_PASS` з `.env` |
| Prometheus | http://localhost:9090 | |
| Grafana | http://localhost:3000 | вхід: `GRAFANA_USER` / `GRAFANA_PASSWORD` з `.env` |

Зупинити: `Ctrl + C` або `docker compose down`. Стерти всі дані й почати з нуля:
`docker compose down -v` (видаляє бази даних).

### Спробуйте за дві хвилини

1. Відкрийте http://localhost:8080, зареєструйтеся та створіть сім'ю.
2. Створіть перший бюджет, наприклад 20 000 грн на цей місяць, і додайте категорію.
3. Додайте кілька витрат. Залишок, смужки категорій і «Хто скільки витратив» оновлюються одразу.
4. На сторінці **Сім'я** створіть код запрошення. В іншому браузері (або в приватному вікні)
   зареєструйте другу людину й приєднайтеся за кодом.
5. Додайте витрату від імені другої людини. Протягом 30 секунд вона з'явиться на екрані першої,
   а **Історія змін** покаже, хто що змінив.

### Робота з API напряму

1. На http://localhost:8001/docs: `POST /auth/register`, потім `POST /auth/login`.
2. `POST /families` повертає **новий** токен, у якому вже є ваша сім'я. Далі використовуйте його.
3. На http://localhost:8002/docs натисніть **Authorize** і вставте токен.

---

## Що вміє система

| Сервіс | Порт | Відповідає за | Основні можливості |
|--------|------|---------------|--------------------|
| [user-service](services/user-service/README.md) | 8001 | акаунти, сім'ї, ролі | реєстрація та вхід (bcrypt, JWT), вхід через Google / Facebook, профіль, сім'ї з кодами запрошення, ролі адміністратор / учасник |
| [budget-service](services/budget-service/README.md) | 8002 | бюджети, категорії, витрати, планові витрати, журнал змін | бюджет на період із загальним лімітом і лімітами за категоріями, витрати, залишок і звіт (за категоріями та учасниками), попередження про ліміт, планові та щомісячні платежі, контроль конфліктів через версію запису, історія змін; видаляє бюджети сім'ї, коли сім'ю видалено (подія від user-service) |
| shopping-service | 8003 | списки покупок і товари | списки й товари з цінами та статусом «куплено», сума списку, пропозиції на основі попередніх покупок, час нагадувань |
| [frontend](frontend/README.md) | 8080 | — | веб-застосунок і API-шлюз: вхід, сім'я, сторінка бюджету з автооновленням |

Кожен сервіс сам перевіряє JWT спільним `JWT_SECRET`; жоден сервіс не звертається до
user-service, щоб перевірити токен. На чужі дані сервіси посилаються лише за ідентифікаторами
(`user_id`, `family_id`).

Завдяки цьому сервіси залишаються незалежними, коли щось ламається:

- **user-service недоступний:** budget-service працює далі, як і сторінка бюджету у
  веб-застосунку (вона показує банер; бракує лише імен учасників і сторінки «Сім'я»).
- **RabbitMQ недоступний:** запити такі ж швидкі; події чекають усередині сервісу й надсилаються,
  щойно RabbitMQ повернеться.
- **Отримувач подій зупинений:** події для нього чекають у його durable-черзі й обробляються,
  коли він запуститься.
- **База даних недоступна:** лише її сервіс відповідає `503`; інші не зачеплені.

## Архітектура

```mermaid
flowchart TB
    subgraph External["Клієнти"]
        WEB(["Браузер<br/>веб-застосунок"])
        DEV(["Розробник<br/>Swagger, адмін-панелі"])
        BOT(["Telegram-бот<br/>(заплановано)"])
    end

    subgraph Docker["Docker Compose — мережа smartfamily-net"]
        GW["frontend<br/>nginx-шлюз<br/>8080 → 80"]

        subgraph Services["Мікросервіси (Python / FastAPI)"]
            US["user-service<br/>8001 → 8000"]
            BS["budget-service<br/>8002 → 8000"]
            SS["shopping-service<br/>8003 → 8000"]
        end

        subgraph DBs["Окрема база для кожного сервісу"]
            UDB[("user-db<br/>PostgreSQL 16")]
            BDB[("budget-db<br/>PostgreSQL 16")]
            SDB[("shopping-db<br/>PostgreSQL 16")]
        end

        RMQ[["rabbitmq<br/>exchange smartfamily.events"]]

        subgraph Monitoring["Моніторинг"]
            PROM["prometheus :9090"]
            GRAF["grafana :3000"]
        end
    end

    WEB -->|"HTTP :8080"| GW
    GW -->|"/api/user/"| US
    GW -->|"/api/budget/"| BS
    GW -->|"/api/shopping/"| SS
    DEV -->|"Swagger :8001-8003"| Services
    BOT -.->|"REST (заплановано)"| SS

    US --> UDB
    BS --> BDB
    SS --> SDB

    US -.->|"user_created, family_*"| RMQ
    BS -.->|"expense_added, budget_limit_*"| RMQ
    RMQ -.->|"family_left"| BS
    SS -.->|"item_purchased"| RMQ
    SS -.->|"GET /balance (заплановано)"| BS

    PROM -.->|"збирає /metrics"| Services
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

Пунктирні лінії — асинхронні зв'язки або частини, які ще заплановані.

### Події (RabbitMQ)

Усі сервіси публікують JSON-події в один topic exchange, `smartfamily.events`; routing key —
назва події. Публікація ніколи не блокує запит: якщо RabbitMQ недоступний, запит усе одно
виконується.

Сервіс, якому потрібні події, оголошує **власну durable-чергу**, названу його іменем, і прив'язує
її до exchange з назвами подій, які він обробляє. Кожен сервіс отримує власну копію; події,
надіслані, поки він зупинений, чекають у його черзі. Повідомлення підтверджується лише після
обробки, а те, яке обробити неможливо, потрапляє в окрему dead-letter-чергу й не блокує інші.

| Подія | Хто публікує | Хто отримує | Деталі |
|-------|--------------|-------------|--------|
| `user_created`, `family_created`, `family_joined` | user-service | — | [EVENTS.md](services/user-service/docs/EVENTS.md) |
| `family_left` | user-service | **budget-service** (черга `budget-service.events`): старі токени учасника одразу перестають діяти; коли сім'ю залишає останній учасник, видаляє її бюджети | [EVENTS.md](services/budget-service/docs/EVENTS.md#consumed-by-budget-service) |
| `expense_added`, `budget_limit_warning` (80%), `budget_limit_exceeded` | budget-service | — | [EVENTS.md](services/budget-service/docs/EVENTS.md) |
| `item_purchased` | shopping-service | — | — |

### Моніторинг

Кожен сервіс віддає `/metrics`; Prometheus збирає їх кожні 15 с
([prometheus.yml](monitoring/prometheus.yml)). У Grafana вже є готові дашборди для user-service і
budget-service.

---

## Розробка

### Структура репозиторію

```
services/
  user-service/       акаунти, сім'ї, JWT               (README, docs/)
  budget-service/     бюджети, витрати, звіти           (README, docs/)
  shopping-service/   списки покупок
frontend/             веб-застосунок + nginx-шлюз       (README)
monitoring/           конфіг Prometheus, дашборди Grafana
.github/workflows/    CI: тести для кожного сервісу
docker-compose.yml    усе, що запускається локально
.env.example          шаблон для .env
```

### Запуск одного сервісу

```bash
docker compose up --build budget-service     # заодно запускає його базу та RabbitMQ
```

Усередині контейнера кожен сервіс слухає порт `8000`, а назовні має свій порт (`8001`, `8002`,
`8003`). Порти баз даних назовні не відкриті.

### Тести та CI

- **budget-service** і **user-service**: pytest на справжньому PostgreSQL, в окремій базі
  `<назва>_test`, тож ваші локальні дані в безпеці. Команди — в README кожного сервісу.
- **shopping-service**: тести в `services/shopping-service/tests/`, у CI поки не запускаються.
- **CI** (GitHub Actions) запускається на кожен pull request у `main`. Перевірка з назвою `test`
  обов'язкова для злиття. Не додавайте у workflow фільтр `paths:`: pull request, який під нього
  не підпадає, вічно чекатиме обов'язкову перевірку.

### Робота з Git

Напряму в `main` ніхто не пушить; `main` завжди має збиратися й працювати.

```bash
git checkout main && git pull origin main
git checkout -b feat/budget-reports          # окрема гілка під кожну фічу
# ...робота, коміти...
git push -u origin feat/budget-reports
```

Далі на GitHub створіть pull request у `main`. Зливайте, коли перевірка `test` зелена.

**Повідомлення комітів** — за [Conventional Commits](https://www.conventionalcommits.org/), коротко
й англійською:

- `feat:` нова функція або ендпоїнт (`feat: add shopping list CRUD`)
- `fix:` виправлення бага (`fix: database connection string`)
- `chore:` конфіги, Docker, залежності (`chore: add rabbitmq to docker-compose`)
- `docs:` лише документація

### Змінні середовища

`.env` живе лише на вашому комп'ютері й доданий у `.gitignore`. **Ніколи не комітьте `.env`.**
Додаючи нову змінну, допишіть її й у `.env.example` із заглушкою, інакше проєкт не запуститься в
інших. `JWT_SECRET` має бути однаковим для всіх сервісів.

### Як додати сервіс

За шаблон беріть `services/budget-service/` або `services/user-service/`:

1. Окрема папка в `services/`, власна база PostgreSQL, наступний вільний порт.
2. `GET /health` (перевіряє свою базу, повертає 503, якщо вона недоступна) і `GET /metrics`.
3. Перевірка JWT спільним `JWT_SECRET`; `user_id` і `family_id` беруться з токена.
4. Додайте його в `docker-compose.yml`, `monitoring/prometheus.yml` і в шлюз у
   `frontend/nginx.conf`.
5. CI-workflow у `.github/workflows/` із job під назвою `test` і без фільтра `paths:`.
