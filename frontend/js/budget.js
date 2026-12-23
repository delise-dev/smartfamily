// The budget page: balance, adding and editing expenses, categories, planned expenses,
// spending per member and the change history. Refreshes itself so the family sees each other's changes.
import { budget, users } from "./api.js";
import {
  dateTime, el, errorBox, field, loading, longDay, meter, money, mount, parseAmount, parseDay,
  percent, shortDay, submitting, toast, todayISO,
} from "./ui.js";

const EXPENSE_PAGE = 50;
const HISTORY_PAGE = 20;
const REFRESH_EVERY = 30_000; // ms
let selectedBudgetId = null; // kept while the app is open, so a reload stays on the same budget

const monthName = new Intl.DateTimeFormat("uk-UA", { month: "long" });
function defaultPeriod(after) {
  const start = after ? new Date(parseDay(after).getFullYear(), parseDay(after).getMonth() + 1, 1) : new Date();
  const first = new Date(start.getFullYear(), start.getMonth(), 1);
  const last = new Date(start.getFullYear(), start.getMonth() + 1, 0);
  const name = monthName.format(first);
  return {
    name: `${name[0].toUpperCase()}${name.slice(1)} ${first.getFullYear()}`,
    start: todayISO(first),
    end: todayISO(last),
  };
}

function pickBudget(budgets) {
  const today = todayISO();
  return budgets.find((b) => b.id === selectedBudgetId)
    ?? budgets.find((b) => b.period_start <= today && today <= b.period_end)
    ?? budgets[0];
}

/** A day picked in a date input -> midday of that day in local time, as an ISO timestamp. */
const middayISO = (day) => new Date(`${day}T12:00`).toISOString();

/** 409 means someone changed the record first: tell the user and show the fresh data. */
function conflictAware(reload) {
  return (error) => {
    if (error.status === 409) {
      toast("Хтось уже змінив цей запис. Показуємо актуальні дані.");
      reload();
      return;
    }
    toast(error.message, "error");
  };
}

const fieldValue = (f) => (f.type === "checkbox" ? String(f.checked) : f.value);

export function budgetView(container, { profile }) {
  let focusAmount = false;
  let shownSignature = null; // what is on screen, to notice changes made by others
  let refreshing = false;

  async function fetchAll() {
    const budgets = await budget.list();
    if (budgets.length === 0) return { budgets };
    const current = pickBudget(budgets);
    const [report, expenses, planned, members] = await Promise.all([
      budget.report(current.id),
      budget.expenses(current.id, { limit: EXPENSE_PAGE }),
      budget.planned(current.id, { status: "planned" }),
      users.members().catch(() => null), // names only: the page works without them
    ]);
    return { budgets, current, report, expenses, planned, members };
  }

  const signature = (data) => JSON.stringify([data.budgets, data.report, data.expenses, data.planned]);

  function show(data) {
    shownSignature = signature(data);
    if (data.budgets.length === 0) {
      mount(container, createBudgetCard({ first: true, onCreated: (b) => { selectedBudgetId = b.id; load(); } }));
    } else {
      selectedBudgetId = data.current.id;
      render(data);
    }
    // Remember the starting value of every field, so a refresh never wipes what the user typed.
    for (const f of container.querySelectorAll("form input, form select")) f.dataset.initial = fieldValue(f);
  }

  /** Full load with a spinner; `quiet` keeps the current page on screen until the new data is here. */
  async function load(quiet = false) {
    if (!quiet) mount(container, loading());
    try {
      show(await fetchAll());
    } catch (error) {
      mount(container, errorBox(error.message, () => load()));
    }
  }
  const reload = () => load(true);

  // --- Auto-refresh ----------------------------------------------------------
  function isBusy() {
    if (container.querySelector(".editing, .new-budget form")) return true;
    if (document.activeElement?.closest?.("form") && container.contains(document.activeElement)) return true;
    return [...container.querySelectorAll("form input, form select")].some((f) => fieldValue(f) !== f.dataset.initial);
  }

  async function refresh() {
    if (!container.isConnected) { stop(); return; }
    if (refreshing || document.visibilityState !== "visible" || shownSignature === null || isBusy()) return;
    refreshing = true;
    try {
      const data = await fetchAll();
      // The user may have started typing, or left the page, while the request was running.
      if (!container.isConnected || isBusy() || signature(data) === shownSignature) return;
      const open = [...container.querySelectorAll("details[open][data-key]")].map((d) => d.dataset.key);
      const scroll = window.scrollY;
      show(data);
      for (const key of open) container.querySelector(`details[data-key="${key}"]`)?.setAttribute("open", "");
      window.scrollTo(0, scroll);
      toast("Бюджет оновлено: є нові зміни від сім'ї.");
    } catch {
      // Keep showing what we have; the next tick tries again.
    } finally {
      refreshing = false;
    }
  }

  const timer = setInterval(refresh, REFRESH_EVERY);
  const onVisible = () => { if (document.visibilityState === "visible") refresh(); };
  document.addEventListener("visibilitychange", onVisible);
  function stop() {
    clearInterval(timer);
    document.removeEventListener("visibilitychange", onVisible);
  }

  // --- Page ------------------------------------------------------------------
  function render({ budgets, current, report, expenses, planned, members }) {
    // members is null when user-service is unavailable: then nobody is a "former" member.
    const names = new Map((members ?? []).map((m) => [m.user_id, m.full_name]));
    const unknown = members ? "Колишній учасник" : "Учасник сім'ї";
    const who = (userId) => (userId === profile.id ? "Ви" : names.get(userId) ?? unknown);
    const categories = report.by_category;
    const categoryName = new Map(categories.map((c) => [c.category_id, c.name]));
    const ctx = { current, report, categories, categoryName, who, reload, currency: report.currency };

    const newBudgetSlot = el("div", { class: "new-budget" });
    const picker = budgets.length > 1
      ? el("label", { class: "field" }, el("span", { class: "visually-hidden" }, "Бюджет"),
        el("select", {
          onchange: (event) => { selectedBudgetId = event.target.value; load(); },
        }, budgets.map((b) => el("option", { value: b.id, selected: b.id === current.id }, b.name))))
      : null;

    mount(container,
      el("div", { class: "page-head" },
        el("div", {},
          el("h1", {}, report.name),
          el("p", { class: "period" }, `${longDay(report.period_start)} — ${longDay(report.period_end)}`),
        ),
        el("span", { class: "spacer" }),
        picker,
        el("button", {
          class: "btn", type: "button",
          onclick: () => mount(newBudgetSlot, createBudgetCard({
            after: budgets[0].period_end,
            onCreated: (b) => { selectedBudgetId = b.id; load(); },
            onCancel: () => mount(newBudgetSlot),
          })),
        }, "Новий бюджет"),
      ),
      newBudgetSlot,
      el("div", { class: "columns" },
        el("div", { class: "stack" },
          balanceCard(report),
          expenseFormCard(ctx, () => { focusAmount = true; }),
          expensesCard(ctx, expenses),
        ),
        el("div", { class: "stack" },
          categoriesCard(ctx),
          plannedCard(ctx, planned),
          membersCard(ctx),
          historyCard(ctx, expenses),
        ),
      ),
    );
    if (focusAmount) {
      focusAmount = false;
      container.querySelector('input[name="amount"]')?.focus();
    }
  }

  load();
}

// --- Cards -------------------------------------------------------------------

function balanceCard(report) {
  const t = report.total;
  const remaining = Number(t.remaining);
  const planned = Number(t.planned);
  const over = remaining < 0;

  let notice = null;
  if (over) notice = el("p", { class: "notice over" }, `Ліміт перевищено на ${money(-remaining, report.currency)}.`);
  else if (t.used_percent >= 80) notice = el("p", { class: "notice warn" }, `Використано ${percent(t.used_percent)} ліміту.`);

  const after = Number(t.remaining_after_planned);
  const plannedNote = planned > 0
    ? el("p", { class: `notice ${after < 0 && !over ? "warn" : "info"}` },
      `Заплановано ще ${money(planned, report.currency)}. `,
      after < 0
        ? `Після оплати бюджет буде перевищено на ${money(-after, report.currency)}.`
        : `Після оплати залишиться ${money(after, report.currency)}.`)
    : null;

  return el("section", { class: "card", "aria-labelledby": "balance-title" },
    el("h2", { id: "balance-title", class: "balance-label" }, over ? "Перевитрата" : "Залишок"),
    el("p", { class: `balance-amount ${over ? "over" : ""}` }, money(over ? -remaining : remaining, report.currency)),
    el("p", { class: "balance-sub" }, `Витрачено ${money(t.spent, report.currency)} з ${money(t.total_limit, report.currency)}`),
    meter(t.used_percent, { label: `Використано ${percent(t.used_percent)} ліміту` }),
    notice,
    plannedNote,
  );
}

function categorySelect(categories, selected = null) {
  return el("select", { name: "category_id" },
    el("option", { value: "" }, "Без категорії"),
    categories.map((c) => el("option", { value: c.category_id, selected: c.category_id === selected }, c.name)),
  );
}

function expenseFormCard({ current, categories, reload, currency }, beforeReload) {
  const amount = el("input", { name: "amount", inputmode: "decimal", autocomplete: "off", placeholder: "0,00", required: true });
  const category = categorySelect(categories);
  const description = el("input", { name: "description", maxlength: "255", placeholder: "Наприклад, продукти в АТБ" });
  const date = el("input", { type: "date", name: "date", value: todayISO(), required: true });

  const form = el("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      const value = parseAmount(amount.value);
      amount.setAttribute("aria-invalid", String(value === null));
      if (value === null) {
        form.querySelector(".form-error").textContent = "Вкажіть суму більше нуля, до двох знаків після коми.";
        amount.focus();
        return;
      }
      const body = { amount: value };
      if (category.value) body.category_id = category.value;
      if (description.value.trim()) body.description = description.value.trim();
      // Today: the server takes the current time. Another day: midday of that day, in local time.
      if (date.value && date.value !== todayISO()) body.spent_at = middayISO(date.value);

      const ok = await submitting(form, "Додаємо…", () => budget.addExpense(current.id, body));
      if (ok) {
        toast(`Витрату ${money(value, currency)} додано.`);
        beforeReload();
        reload();
      }
    },
  },
    el("div", { class: "row" }, field(`Сума, ${currency === "UAH" ? "грн" : currency}`, amount), field("Категорія", category)),
    el("div", { class: "row" }, field("Опис", description), field("Дата", date)),
    el("p", { class: "form-error", role: "alert" }),
    el("div", {}, el("button", { class: "btn btn-primary", type: "submit" }, "Додати витрату")),
  );

  return el("section", { class: "card", "aria-labelledby": "add-expense-title" },
    el("div", { class: "card-head" }, el("h2", { id: "add-expense-title" }, "Нова витрата")),
    form,
  );
}

function expensesCard(ctx, expenses) {
  const { current, categoryName, who, reload, currency } = ctx;

  function row(e) {
    const title = e.description || categoryName.get(e.category_id) || "Без опису";
    const meta = [shortDay(e.spent_at), who(e.user_id), e.description ? categoryName.get(e.category_id) : null]
      .filter(Boolean).join(" · ");
    const li = el("li", {},
      el("div", { class: "main" }, el("div", { class: "title" }, title), el("div", { class: "meta" }, meta)),
      el("span", { class: "amount" }, money(e.amount, currency)),
      el("div", { class: "actions" },
        el("button", {
          class: "btn btn-small btn-quiet", type: "button", "aria-label": `Змінити витрату «${title}»`,
          onclick: () => {
            const editing = editRow(e, title);
            li.replaceWith(editing);
            editing.querySelector("input").focus();
          },
        }, "Змінити"),
        el("button", {
          class: "btn btn-small btn-quiet", type: "button", "aria-label": `Видалити витрату «${title}»`,
          onclick: async (event) => {
            if (!confirm(`Видалити витрату «${title}» на ${money(e.amount, currency)}?`)) return;
            event.currentTarget.disabled = true;
            try {
              await budget.deleteExpense(current.id, e.id);
              toast("Витрату видалено.");
              reload();
            } catch (error) {
              conflictAware(reload)(error);
            }
          },
        }, "Видалити"),
      ),
    );
    return li;
  }

  function editRow(e, title) {
    const originalDay = todayISO(new Date(e.spent_at));
    const amount = el("input", {
      name: "amount", inputmode: "decimal", autocomplete: "off", required: true, value: e.amount.replace(".", ","),
    });
    const category = categorySelect(ctx.categories, e.category_id);
    const description = el("input", { name: "description", maxlength: "255", value: e.description ?? "" });
    const date = el("input", { type: "date", name: "date", required: true, value: originalDay });

    const cancel = () => li.replaceWith(row(e));
    const form = el("form", {
      "aria-label": `Зміна витрати «${title}»`,
      onkeydown: (event) => { if (event.key === "Escape") cancel(); },
      onsubmit: async (event) => {
        event.preventDefault();
        const value = parseAmount(amount.value);
        amount.setAttribute("aria-invalid", String(value === null));
        if (value === null) {
          form.querySelector(".form-error").textContent = "Вкажіть суму більше нуля, до двох знаків після коми.";
          amount.focus();
          return;
        }
        // Send only what changed, with the version we saw: a newer edit by someone else gives 409.
        const body = { version: e.version };
        if (value !== Number(e.amount).toFixed(2)) body.amount = value;
        if ((category.value || null) !== (e.category_id ?? null)) body.category_id = category.value || null;
        const text = description.value.trim() || null;
        if (text !== (e.description ?? null)) body.description = text;
        if (date.value !== originalDay) body.spent_at = middayISO(date.value);
        if (Object.keys(body).length === 1) { cancel(); return; }

        let conflict = false;
        const ok = await submitting(form, "Зберігаємо…", () =>
          budget.updateExpense(current.id, e.id, body).catch((error) => {
            if (error.status !== 409) throw error;
            conflict = true;
          }));
        if (conflict) conflictAware(reload)({ status: 409 });
        else if (ok) { toast("Витрату змінено."); reload(); }
      },
    },
      el("p", { class: "edit-title" }, `Зміна витрати «${title}»`),
      el("div", { class: "row" }, field("Сума", amount), field("Категорія", category)),
      el("div", { class: "row" }, field("Опис", description), field("Дата", date)),
      el("p", { class: "form-error", role: "alert" }),
      el("div", { class: "row-buttons" },
        el("button", { class: "btn btn-primary btn-small", type: "submit" }, "Зберегти"),
        el("button", { class: "btn btn-small", type: "button", onclick: cancel }, "Скасувати"),
      ),
    );
    const li = el("li", { class: "editing" }, form);
    return li;
  }

  return el("section", { class: "card", "aria-labelledby": "expenses-title" },
    el("div", { class: "card-head" },
      el("h2", { id: "expenses-title" }, "Витрати"),
      expenses.length === EXPENSE_PAGE ? el("span", { class: "hint" }, `${EXPENSE_PAGE} останніх`) : null,
    ),
    expenses.length
      ? el("ul", { class: "list" }, expenses.map(row))
      : el("p", { class: "empty" }, "Ще немає витрат у цьому бюджеті. Додайте першу у формі вище."),
  );
}

function categoriesCard({ current, report, categories, reload, currency }) {
  const rows = categories.map((c) => {
    const over = Number(c.remaining) < 0;
    return el("div", { class: "cat-row" },
      el("div", { class: "cat-line" },
        el("span", { class: "name" }, c.name, over ? " " : null, over ? el("span", { class: "badge over" }, "перевищено") : null),
        el("span", { class: "nums" }, `${money(c.spent, currency)} / ${money(c.limit_amount, currency)}`),
      ),
      meter(c.used_percent, { thin: true, label: `${c.name}: використано ${percent(c.used_percent)}` }),
      Number(c.planned) > 0 ? el("span", { class: "meta muted small" }, `ще заплановано ${money(c.planned, currency)}`) : null,
    );
  });

  const name = el("input", { name: "name", required: true, maxlength: "100", placeholder: "Продукти" });
  const limit = el("input", { name: "limit", inputmode: "decimal", required: true, placeholder: "0,00", autocomplete: "off" });
  const form = el("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      const value = parseAmount(limit.value);
      limit.setAttribute("aria-invalid", String(value === null));
      if (value === null) {
        form.querySelector(".form-error").textContent = "Ліміт має бути більше нуля.";
        return;
      }
      const ok = await submitting(form, "Додаємо…", () =>
        budget.addCategory(current.id, { name: name.value.trim(), limit_amount: value }).catch((e) => {
          if (e.status === 409) throw new Error("Категорія з такою назвою вже є в цьому бюджеті.");
          throw e;
        }));
      if (ok) { toast(`Категорію «${name.value.trim()}» додано.`); reload(); }
    },
  },
    el("div", { class: "row" }, field("Назва", name), field("Ліміт", limit)),
    el("p", { class: "form-error", role: "alert" }),
    el("div", {}, el("button", { class: "btn", type: "submit" }, "Додати категорію")),
  );

  const uncategorized = Number(report.uncategorized_spent);
  return el("section", { class: "card", "aria-labelledby": "categories-title" },
    el("div", { class: "card-head" }, el("h2", { id: "categories-title" }, "Категорії")),
    rows.length
      ? el("div", {}, rows)
      : el("p", { class: "empty" }, "Категорії мають власні ліміти, наприклад «Продукти» або «Транспорт». Вони необов'язкові."),
    uncategorized > 0 ? el("p", { class: "muted small card-intro" }, `Без категорії: ${money(uncategorized, currency)}`) : null,
    el("details", { "data-key": "add-category", open: rows.length === 0 }, el("summary", {}, "Додати категорію"), form),
  );
}

function plannedCard({ current, categories, categoryName, reload, currency }, planned) {
  const today = todayISO();
  const items = planned.map((p) => {
    const overdue = p.due_date < today;
    const meta = [`до ${shortDay(p.due_date)}`, categoryName.get(p.category_id)].filter(Boolean).join(" · ");
    const act = (label, busy, call, done) => el("button", {
      class: `btn btn-small ${label === "Оплатити" ? "btn-primary" : ""}`, type: "button",
      "aria-label": `${label}: ${p.description}`,
      onclick: async (event) => {
        const button = event.currentTarget;
        button.disabled = true;
        button.textContent = busy;
        try {
          await call();
          toast(done);
          reload();
        } catch (error) {
          button.disabled = false;
          button.textContent = label;
          conflictAware(reload)(error);
        }
      },
    }, label);
    return el("li", {},
      el("div", { class: "main" },
        el("div", { class: "title" }, p.description, " ",
          p.recurrence === "monthly" ? el("span", { class: "badge accent" }, "щомісяця") : null, " ",
          overdue ? el("span", { class: "badge over" }, "прострочено") : null),
        el("div", { class: "meta" }, meta),
      ),
      el("span", { class: "amount" }, money(p.amount, currency)),
      el("div", { class: "actions" },
        act("Оплатити", "…", () => budget.payPlanned(current.id, p), `«${p.description}» оплачено і записано у витрати.`),
        act("Пропустити", "…", () => budget.skipPlanned(current.id, p), `«${p.description}» пропущено цього разу.`),
      ),
    );
  });

  const description = el("input", { name: "description", required: true, maxlength: "255", placeholder: "Оренда квартири" });
  const amount = el("input", { name: "amount", inputmode: "decimal", required: true, placeholder: "0,00", autocomplete: "off" });
  const due = el("input", {
    type: "date", name: "due_date", required: true, min: current.period_start, max: current.period_end,
    value: today >= current.period_start && today <= current.period_end ? today : current.period_start,
  });
  const category = categorySelect(categories);
  const monthly = el("input", { type: "checkbox", name: "monthly" });
  const form = el("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      const value = parseAmount(amount.value);
      amount.setAttribute("aria-invalid", String(value === null));
      if (value === null) {
        form.querySelector(".form-error").textContent = "Вкажіть суму більше нуля.";
        return;
      }
      const body = {
        description: description.value.trim(), amount: value, due_date: due.value,
        recurrence: monthly.checked ? "monthly" : "none",
      };
      if (category.value) body.category_id = category.value;
      const ok = await submitting(form, "Плануємо…", () => budget.addPlanned(current.id, body));
      if (ok) { toast(`«${body.description}» заплановано на ${shortDay(body.due_date)}`); reload(); }
    },
  },
    field("Що оплатити", description),
    el("div", { class: "row" }, field("Сума", amount), field("Дата", due)),
    field("Категорія", category),
    el("label", { class: "check" }, monthly, "Повторювати щомісяця"),
    el("p", { class: "form-error", role: "alert" }),
    el("div", {}, el("button", { class: "btn", type: "submit" }, "Запланувати")),
  );

  return el("section", { class: "card", "aria-labelledby": "planned-title" },
    el("div", { class: "card-head" },
      el("h2", { id: "planned-title" }, "Заплановано"),
      el("span", { class: "hint" }, "Оплата створює витрату"),
    ),
    items.length
      ? el("ul", { class: "list planned" }, items)
      : el("p", { class: "empty" }, "Немає запланованих витрат. Додайте те, що треба оплатити до кінця періоду: оренду, комуналку, подарунок."),
    el("details", { "data-key": "add-planned" }, el("summary", {}, "Запланувати витрату"), form),
  );
}

function expenseCount(n) {
  const mod10 = n % 10, mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return `${n} витрата`;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${n} витрати`;
  return `${n} витрат`;
}

function membersCard({ report, who, currency }) {
  const members = report.by_member;
  return el("section", { class: "card", "aria-labelledby": "members-spent-title" },
    el("div", { class: "card-head" }, el("h2", { id: "members-spent-title" }, "Хто скільки витратив")),
    members.length
      ? el("div", {}, members.map((m) => el("div", { class: "cat-row" },
        el("div", { class: "cat-line" },
          el("span", { class: "name" }, who(m.user_id)),
          el("span", { class: "nums" }, money(m.spent, currency)),
        ),
        meter(m.share_percent, { thin: true, neutral: true, label: `${who(m.user_id)}: ${percent(m.share_percent)} усіх витрат` }),
        el("span", { class: "meta muted small" }, `${expenseCount(m.expense_count)} · ${percent(m.share_percent)} усіх витрат`),
      )))
      : el("p", { class: "empty" }, "Тут буде видно, хто з сім'ї скільки витратив, щойно з'являться витрати."),
  );
}

// --- Change history ------------------------------------------------------------

const FIELD_NAMES = {
  amount: "сума", limit_amount: "ліміт", total_limit: "загальний ліміт", category_id: "категорія",
  description: "опис", name: "назва", spent_at: "дата", due_date: "дата оплати",
  period_start: "початок", period_end: "кінець", recurrence: "повтор", status: "статус",
};
const HIDDEN_FIELDS = new Set(["user_id", "expense_id", "currency"]);
const STATUS = { planned: "заплановано", paid: "оплачено", skipped: "пропущено" };
const RECURRENCE = { none: "одноразово", monthly: "щомісяця" };
const ACTIONS = {
  expense: ["Додано витрату", "Видалено витрату", "Змінено витрату"],
  category: ["Додано категорію", "Видалено категорію", "Змінено категорію"],
  planned_expense: ["Заплановано витрату", "Видалено заплановану витрату", "Змінено заплановану витрату"],
  budget: ["Створено бюджет", "Видалено бюджет", "Змінено бюджет"],
};

function historyCard({ current, categoryName, who, currency }, expenses) {
  const body = el("div", { class: "history" });
  let offset = 0;
  let started = false;
  // Names of things, to say *which* expense or category changed. Filled from the current data
  // and from the history itself (create and delete entries carry every field).
  const labels = new Map(categoryName);
  for (const e of expenses) labels.set(e.id, e.description || money(e.amount, currency));

  const fmt = (key, value) => {
    if (value == null || value === "") return key === "category_id" ? "без категорії" : "порожньо";
    switch (key) {
      case "amount": case "limit_amount": case "total_limit": return money(value, currency);
      case "category_id": return labels.get(value) ?? "видалена категорія";
      case "spent_at": case "due_date": case "period_start": case "period_end": return shortDay(value);
      case "status": return STATUS[value] ?? value;
      case "recurrence": return RECURRENCE[value] ?? value;
      default: return `«${value}»`;
    }
  };

  function remember(entry) {
    if (labels.has(entry.entity_id)) return;
    const c = entry.changes;
    const pick = (key) => c[key]?.new ?? c[key]?.old;
    const label = pick("description") ?? pick("name") ?? (pick("amount") ? money(pick("amount"), currency) : null);
    if (label) labels.set(entry.entity_id, label);
  }

  function describe(entry) {
    const c = entry.changes;
    const value = (key) => c[key]?.new ?? c[key]?.old;
    // Created or deleted: the name it had then. Changed: its current name.
    const label = (entry.action !== "update" && (value("description") ?? value("name"))) || labels.get(entry.entity_id);
    const quoted = label ? ` «${label}»` : "";
    const sum = value("amount") ? ` — ${money(value("amount"), currency)}` : "";
    const [created, deleted, changed] = ACTIONS[entry.entity_type];

    if (entry.entity_type === "planned_expense" && entry.action === "update" && c.status) {
      if (c.status.new === "paid") return `Оплачено заплановану витрату${quoted}`;
      if (c.status.new === "skipped") return `Пропущено заплановану витрату${quoted}`;
    }
    if (entry.action === "create") {
      if (entry.entity_type === "category") return `${created}${quoted} з лімітом ${fmt("limit_amount", value("limit_amount"))}`;
      if (entry.entity_type === "budget") return `${created}${quoted} з лімітом ${fmt("total_limit", value("total_limit"))}`;
      if (entry.entity_type === "planned_expense") return `${created}${quoted}${sum} на ${fmt("due_date", value("due_date"))}`;
      return `${created}${quoted}${sum}`;
    }
    if (entry.action === "delete") return `${deleted}${quoted}${entry.entity_type === "expense" ? sum : ""}`;
    const parts = Object.entries(c)
      .filter(([key]) => !HIDDEN_FIELDS.has(key))
      .map(([key, change]) => `${FIELD_NAMES[key] ?? key}: ${fmt(key, change.old)} → ${fmt(key, change.new)}`);
    return `${changed}${quoted}${parts.length ? `: ${parts.join("; ")}` : ""}`;
  }

  async function loadPage() {
    const more = body.querySelector(".more");
    if (more) { more.disabled = true; more.textContent = "Завантаження…"; } else mount(body, loading());
    try {
      const entries = await budget.audit(current.id, { limit: HISTORY_PAGE, offset });
      offset += entries.length;
      entries.forEach(remember);
      const items = entries.map((entry) => el("li", {},
        el("div", { class: "main" },
          el("div", { class: "title" }, describe(entry)),
          el("div", { class: "meta" }, `${dateTime(entry.created_at)} · ${who(entry.user_id)}`),
        ),
      ));
      if (!more) mount(body, items.length ? el("ul", { class: "list" }) : el("p", { class: "empty" }, "Змін ще не було."));
      body.querySelector("ul")?.append(...items);
      more?.remove();
      if (entries.length === HISTORY_PAGE) {
        body.append(el("button", { class: "btn btn-small more", type: "button", onclick: loadPage }, "Показати ще"));
      }
    } catch (error) {
      if (more) {
        more.disabled = false;
        more.textContent = "Показати ще";
        toast(error.message, "error");
      } else {
        mount(body, errorBox(error.message, loadPage));
      }
    }
  }

  return el("section", { class: "card", "aria-label": "Історія змін" },
    el("details", {
      "data-key": "history",
      ontoggle: (event) => { if (event.currentTarget.open && !started) { started = true; loadPage(); } },
    },
      el("summary", {}, "Історія змін"),
      el("p", { class: "muted small card-intro" }, "Хто і що змінював у цьому бюджеті."),
      body,
    ),
  );
}

// --- New budget ----------------------------------------------------------------

function createBudgetCard({ first = false, after, onCreated, onCancel }) {
  const period = defaultPeriod(after);
  const name = el("input", { name: "name", required: true, maxlength: "100", value: period.name });
  const start = el("input", { type: "date", name: "period_start", required: true, value: period.start });
  const end = el("input", { type: "date", name: "period_end", required: true, value: period.end });
  const limit = el("input", { name: "total_limit", inputmode: "decimal", required: true, placeholder: "0,00", autocomplete: "off" });

  const form = el("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      const error = form.querySelector(".form-error");
      const value = parseAmount(limit.value);
      limit.setAttribute("aria-invalid", String(value === null));
      if (value === null) { error.textContent = "Вкажіть загальний ліміт більше нуля."; return; }
      if (end.value < start.value) { error.textContent = "Кінець періоду не може бути раніше за початок."; return; }
      let created;
      const ok = await submitting(form, "Створюємо…", async () => {
        created = await budget.create({
          name: name.value.trim(), period_start: start.value, period_end: end.value, total_limit: value, currency: "UAH",
        });
      });
      if (ok) { toast(`Бюджет «${created.name}» створено.`); onCreated(created); }
    },
  },
    field("Назва", name),
    el("div", { class: "row" }, field("Початок", start), field("Кінець", end)),
    field("Загальний ліміт, грн", limit, "Скільки сім'я планує витратити за цей період."),
    el("p", { class: "form-error", role: "alert" }),
    el("div", { class: "row" },
      el("button", { class: "btn btn-primary", type: "submit" }, "Створити бюджет"),
      onCancel ? el("button", { class: "btn", type: "button", onclick: onCancel }, "Скасувати") : null,
    ),
  );
  requestAnimationFrame(() => limit.focus());

  return el("section", { class: `card ${first ? "narrow" : ""}`, "aria-labelledby": "new-budget-title" },
    el("div", { class: "card-head" }, el("h2", { id: "new-budget-title" }, first ? "Створіть перший бюджет" : "Новий бюджет")),
    first ? el("p", { class: "muted small card-intro" }, "Бюджет — це ліміт витрат сім'ї на період, зазвичай на місяць. Його бачать і змінюють усі учасники.") : null,
    form,
  );
}
