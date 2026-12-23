// The budget page: balance, adding an expense, categories, expenses, planned expenses.
import { budget, users } from "./api.js";
import {
  el, errorBox, field, loading, longDay, meter, money, mount, parseAmount, parseDay,
  shortDay, submitting, toast, todayISO,
} from "./ui.js";

const EXPENSE_PAGE = 50;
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

export function budgetView(container, { profile }) {
  let focusAmount = false;

  async function load() {
    mount(container, loading());
    let budgets;
    try {
      budgets = await budget.list();
    } catch (error) {
      mount(container, errorBox(error.message, load));
      return;
    }
    if (budgets.length === 0) {
      mount(container, createBudgetCard({ first: true, onCreated: (b) => { selectedBudgetId = b.id; load(); } }));
      return;
    }
    const current = pickBudget(budgets);
    selectedBudgetId = current.id;
    try {
      const [report, expenses, planned, members] = await Promise.all([
        budget.report(current.id),
        budget.expenses(current.id, { limit: EXPENSE_PAGE }),
        budget.planned(current.id, { status: "planned" }),
        users.members().catch(() => []), // names only: the page works without them
      ]);
      render({ budgets, current, report, expenses, planned, members });
    } catch (error) {
      mount(container, errorBox(error.message, load));
    }
  }

  function render({ budgets, current, report, expenses, planned, members }) {
    const names = new Map(members.map((m) => [m.user_id, m.full_name]));
    const who = (userId) => (userId === profile.id ? "Ви" : names.get(userId) ?? "Колишній учасник");
    const categories = report.by_category;
    const categoryName = new Map(categories.map((c) => [c.category_id, c.name]));
    const ctx = { current, report, categories, categoryName, who, reload: load, currency: report.currency };

    const newBudgetSlot = el("div");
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
  else if (t.used_percent >= 80) notice = el("p", { class: "notice warn" }, `Використано ${t.used_percent}% ліміту.`);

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
    meter(t.used_percent, { label: `Використано ${t.used_percent}% ліміту` }),
    notice,
    plannedNote,
  );
}

function categorySelect(categories, name = "category_id") {
  return el("select", { name },
    el("option", { value: "" }, "Без категорії"),
    categories.map((c) => el("option", { value: c.category_id }, c.name)),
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
      if (date.value && date.value !== todayISO()) body.spent_at = new Date(`${date.value}T12:00`).toISOString();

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

function expensesCard({ current, categoryName, who, reload, currency }, expenses) {
  const items = expenses.map((e) => {
    const title = e.description || categoryName.get(e.category_id) || "Без опису";
    const meta = [shortDay(e.spent_at), who(e.user_id), e.description ? categoryName.get(e.category_id) : null]
      .filter(Boolean).join(" · ");
    return el("li", {},
      el("div", { class: "main" }, el("div", { class: "title" }, title), el("div", { class: "meta" }, meta)),
      el("span", { class: "amount" }, money(e.amount, currency)),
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
    );
  });

  return el("section", { class: "card", "aria-labelledby": "expenses-title" },
    el("div", { class: "card-head" },
      el("h2", { id: "expenses-title" }, "Витрати"),
      expenses.length === EXPENSE_PAGE ? el("span", { class: "hint" }, `${EXPENSE_PAGE} останніх`) : null,
    ),
    items.length
      ? el("ul", { class: "list" }, items)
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
      meter(c.used_percent, { thin: true, label: `${c.name}: використано ${c.used_percent}%` }),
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
    el("details", { open: rows.length === 0 }, el("summary", {}, "Додати категорію"), form),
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
    el("details", {}, el("summary", {}, "Запланувати витрату"), form),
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

