# frontend

The SmartFamily web app and API gateway. An nginx container serves the pages and passes
`/api/<service>/...` on to the services, so the browser talks to one address and no service
needs CORS.

```
browser ──► frontend :8080 ──► /api/user/...     → user-service:8000
                          ├──► /api/budget/...   → budget-service:8000
                          └──► /api/shopping/... → shopping-service:8000
```

## Run

```bash
docker compose up --build frontend user-service budget-service
```

Open http://localhost:8080. Register, create a family, then create the first budget.

To invite someone: as the family admin, open **Сім'я**, create a code, and give it to the other
person. They register and enter the code on the start screen.

## What is in it

| Screen | What it does | Services |
|--------|--------------|----------|
| Login / registration | email and password; after registering you are logged in right away | user |
| Start | create a family or join one with an invite code | user |
| Бюджет | balance, add and edit expenses, expenses list, categories with limits, planned expenses (pay / skip), who spent how much, change history | budget, user (member names) |
| Сім'я | members and roles; invite codes for admins | user |

No build step and no dependencies: plain HTML, CSS and ES modules.

| File | Role |
|------|------|
| `nginx.conf` | gateway routes, security headers (strict CSP: no inline scripts or styles) |
| `js/api.js` | all API calls, the token, error messages |
| `js/ui.js` | DOM helpers, money and date formatting, toasts, progress bars |
| `js/main.js` | which screen to show, header, token refresh |
| `js/auth.js`, `js/budget.js`, `js/family.js` | the screens |

## Behaviour worth knowing

- **Token.** Stored in `localStorage`, renewed through `POST /auth/refresh` when less than
  10 minutes are left. If a service answers `401`, the app returns to the login screen with
  "Сесія закінчилась", or with "Ви більше не учасник цієї сім'ї" if budget-service says the user
  was removed from the family.
- **Family.** Creating or joining a family returns a new token that contains `family_id`; the app
  switches to it immediately.
- **Errors.** A service that is down shows "<service> зараз недоступний" with a retry button; the
  other pages keep working. If **user-service** is down, the app still opens: it takes the user and family
  ids from the token (every service checks the token itself), shows the budget page with a banner,
  and leaves out only member names and the Сім'я page. "Спробувати ще раз" reloads once it's back. A `409` (someone else changed the record first) reloads the data and
  says so.
- **Editing.** An expense is edited in place; only changed fields are sent, with the `version`
  that was on screen. Escape cancels.
- **Auto-refresh.** The budget page checks for changes every 30 seconds and when the tab is
  opened again, and redraws only if something changed ("Бюджет оновлено"). It waits while you
  are typing in a form or editing an expense, so nothing you typed is lost.
- **Change history** reads the audit log (`GET /budgets/{id}/audit`), 20 entries at a time, and
  describes each change in words: who, when, which fields from what to what.
- **Text from users** is always inserted as text, never as HTML.
- **Dark mode** follows the system setting.

## Not yet

- Shopping lists: shopping-service has no login check and uses numeric `family_id`, so it can't be
  linked to a family yet.
- Editing budgets, categories and planned expenses, and carrying monthly payments over to a new
  budget, exist in the API but not in the UI.
