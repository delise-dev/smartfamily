// Sign in / register, and creating or joining a family (budgets belong to a family).
import { users } from "./api.js";
import { el, field, mount, submitting } from "./ui.js";

/** Replaces the message of known API errors with a clearer one. */
function explain(error, messages) {
  const message = messages[error.status];
  if (message) throw new Error(message);
  throw error;
}

function brand() {
  return el("div", { class: "brand" },
    el("div", { class: "brand-mark", "aria-hidden": "true" }, "SF"),
    el("div", {}, el("div", { class: "brand-name" }, "SmartFamily"),
      el("div", { class: "brand-family" }, "Сімейний бюджет і спільні покупки")),
  );
}

export function authView({ notice, onLoggedIn }) {
  let mode = "login";
  const card = el("section", { class: "card narrow", "aria-labelledby": "auth-title" });

  function render() {
    const isLogin = mode === "login";
    const email = el("input", { type: "email", name: "email", autocomplete: "email", required: true });
    const password = el("input", {
      type: "password", name: "password", required: true, minlength: isLogin ? null : "8",
      autocomplete: isLogin ? "current-password" : "new-password",
    });
    const fullName = isLogin ? null : el("input", { name: "full_name", autocomplete: "name", required: true, maxlength: "100" });

    const form = el("form", {
      novalidate: false,
      onsubmit: async (event) => {
        event.preventDefault();
        const credentials = { email: email.value.trim(), password: password.value };
        await submitting(form, isLogin ? "Входимо…" : "Створюємо акаунт…", async () => {
          if (!isLogin) {
            await users.register({ ...credentials, full_name: fullName.value.trim() })
              .catch((e) => explain(e, { 409: "Цей email уже зареєстровано. Увійдіть." }));
          }
          const token = await users.login(credentials)
            .catch((e) => explain(e, { 401: "Неправильний email або пароль." }));
          onLoggedIn(token.access_token);
        });
      },
    },
      fullName ? field("Ім'я", fullName, "Так вас бачитимуть інші учасники сім'ї.") : null,
      field("Email", email),
      field("Пароль", password, isLogin ? null : "Щонайменше 8 символів."),
      el("p", { class: "form-error", role: "alert" }),
      el("button", { class: "btn btn-primary", type: "submit" }, isLogin ? "Увійти" : "Зареєструватися"),
    );

    const tab = (value, label) => el("button", {
      type: "button", role: "tab", "aria-selected": String(mode === value),
      onclick: () => { if (mode !== value) { mode = value; render(); } },
    }, label);

    mount(card,
      brand(),
      el("h1", { id: "auth-title", class: "visually-hidden" }, isLogin ? "Вхід" : "Реєстрація"),
      el("div", { class: "tabs", role: "tablist" }, tab("login", "Вхід"), tab("register", "Реєстрація")),
      notice ? el("p", { class: "notice info" }, notice) : null,
      form,
    );
    card.querySelector(".brand").classList.add("auth-brand");
    requestAnimationFrame(() => (fullName ?? email).focus());
  }

  render();
  return el("main", { class: "page" }, card);
}

export function onboardingView({ profile, onJoined, onLogout }) {
  const name = el("input", { name: "name", required: true, maxlength: "100", placeholder: "Наприклад, Коваленки" });
  const createForm = el("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      await submitting(createForm, "Створюємо…", async () => onJoined(await users.createFamily(name.value.trim())));
    },
  },
    field("Назва сім'ї", name),
    el("p", { class: "form-error", role: "alert" }),
    el("button", { class: "btn btn-primary", type: "submit" }, "Створити сім'ю"),
  );

  const code = el("input", { name: "code", required: true, maxlength: "32", autocomplete: "off", spellcheck: "false" });
  const joinForm = el("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      await submitting(joinForm, "Приєднуємося…", async () => onJoined(
        await users.joinFamily(code.value.trim()).catch((e) => explain(e, {
          404: "Код не знайдено, або він уже використаний чи прострочений. Попросіть новий.",
          409: "Ви вже є учасником сім'ї.",
        })),
      ));
    },
  },
    field("Код запрошення", code, "Код створює адміністратор сім'ї на сторінці «Сім'я»."),
    el("p", { class: "form-error", role: "alert" }),
    el("button", { class: "btn", type: "submit" }, "Приєднатися"),
  );

  return el("main", { class: "page" },
    el("div", { class: "page-head" },
      el("div", {},
        el("h1", {}, `Вітаємо, ${profile.full_name}!`),
        el("p", { class: "muted" }, "Бюджети належать сім'ї. Створіть свою або приєднайтеся за кодом запрошення."),
      ),
      el("span", { class: "spacer" }),
      el("button", { class: "btn btn-small", type: "button", onclick: onLogout }, "Вийти"),
    ),
    el("div", { class: "split" },
      el("section", { class: "card" }, el("div", { class: "card-head" }, el("h2", {}, "Нова сім'я")),
        el("p", { class: "muted small card-intro" }, "Ви станете адміністратором і зможете запрошувати інших."), createForm),
      el("section", { class: "card" }, el("div", { class: "card-head" }, el("h2", {}, "Приєднатися до сім'ї")), joinForm),
    ),
  );
}
