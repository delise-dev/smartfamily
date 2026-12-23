// The family page: who is in the family, and (for admins) invite codes.
import { users } from "./api.js";
import { dateTime, el, errorBox, loading, mount, toast } from "./ui.js";

export function familyView(container, { profile }) {
  async function load() {
    mount(container, loading());
    try {
      const family = await users.family();
      render(family);
    } catch (error) {
      mount(container, errorBox(error.message, load));
    }
  }

  function render(family) {
    const isAdmin = profile.role === "admin";
    const members = [...family.members].sort((a, b) =>
      (a.role === b.role ? a.full_name.localeCompare(b.full_name, "uk") : a.role === "admin" ? -1 : 1));

    const list = el("ul", { class: "list" }, members.map((m) => el("li", {},
      el("div", { class: "main" },
        el("div", { class: "title" }, m.full_name, m.user_id === profile.id ? " (ви)" : null),
        el("div", { class: "meta" }, m.email),
      ),
      el("span", { class: `badge ${m.role === "admin" ? "accent" : ""}` }, m.role === "admin" ? "адміністратор" : "учасник"),
    )));

    mount(container,
      el("div", { class: "page-head" },
        el("div", {},
          el("h1", {}, family.name),
          el("p", { class: "period" }, `${members.length} ${plural(members.length, "учасник", "учасники", "учасників")}`),
        ),
      ),
      el("div", { class: "columns" },
        el("section", { class: "card", "aria-labelledby": "members-title" },
          el("div", { class: "card-head" }, el("h2", { id: "members-title" }, "Учасники")),
          list,
        ),
        isAdmin ? inviteCard() : el("section", { class: "card", "aria-labelledby": "invite-title" },
          el("div", { class: "card-head" }, el("h2", { id: "invite-title" }, "Запросити")),
          el("p", { class: "muted small" }, "Запрошення створює адміністратор сім'ї. Попросіть його надіслати код новому учаснику."),
        ),
      ),
    );
  }

  load();
}

function inviteCard() {
  const result = el("div");
  const button = el("button", {
    class: "btn btn-primary", type: "button",
    onclick: async () => {
      button.disabled = true;
      button.textContent = "Створюємо…";
      try {
        const invite = await users.createInvite();
        mount(result, inviteCode(invite));
        button.textContent = "Створити інший код";
      } catch (error) {
        toast(error.message, "error");
        button.textContent = "Створити код запрошення";
      } finally {
        button.disabled = false;
      }
    },
  }, "Створити код запрошення");

  return el("section", { class: "card", "aria-labelledby": "invite-title" },
    el("div", { class: "card-head" }, el("h2", { id: "invite-title" }, "Запросити")),
    el("p", { class: "muted small card-intro" },
      "Код одноразовий і діє 72 години. Новий учасник вводить його після реєстрації."),
    result,
    button,
  );
}

function inviteCode(invite) {
  const copy = el("button", {
    class: "btn btn-small", type: "button",
    onclick: async () => {
      try {
        await navigator.clipboard.writeText(invite.code);
        toast("Код скопійовано.");
      } catch {
        toast("Не вдалося скопіювати. Виділіть код і скопіюйте вручну.", "error");
      }
    },
  }, "Копіювати");
  return el("div", { class: "invite" },
    el("div", { class: "invite-line" }, el("span", { class: "code" }, invite.code), copy),
    el("p", { class: "muted small" }, `Діє до ${dateTime(invite.expires_at)}`),
  );
}

function plural(n, one, few, many) {
  const mod10 = n % 10, mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}
