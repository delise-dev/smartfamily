// App shell: decides which screen to show and keeps the token fresh.
import { session, users } from "./api.js";
import { authView, onboardingView } from "./auth.js";
import { budgetView } from "./budget.js";
import { familyView } from "./family.js";
import { el, errorBox, loading, mount, toast } from "./ui.js";

const app = document.getElementById("app");
const ROUTES = {
  "#/budget": { title: "Бюджет", view: budgetView },
  "#/family": { title: "Сім'я", view: familyView },
};
const REFRESH_BEFORE = 10 * 60; // seconds left on the token when we ask for a new one

let profile = null;
let family = null;

function showLogin(notice) {
  profile = null;
  family = null;
  document.title = "Вхід · SmartFamily";
  mount(app, authView({ notice, onLoggedIn: (token) => { session.set(token); boot(); } }));
}

function logout() {
  session.clear();
  showLogin();
}

session.onExpired(() => showLogin("Сесія закінчилась. Увійдіть ще раз."));

async function boot() {
  if (!session.current()) { showLogin(); return; }
  mount(app, el("main", { class: "page" }, loading()));
  try {
    profile = await users.me();
    family = profile.family_id ? await users.family() : null;
  } catch (error) {
    if (error.status === 401) return; // onExpired already showed the login screen
    mount(app, el("main", { class: "page" }, errorBox(error.message, boot)));
    return;
  }
  if (!family) {
    document.title = "Сім'я · SmartFamily";
    mount(app, onboardingView({
      profile,
      onLogout: logout,
      onJoined: (access) => {
        session.set(access.access_token); // the new token carries family_id
        toast(`Ви в сім'ї «${access.family.name}».`);
        boot();
      },
    }));
    return;
  }
  render();
}

function render() {
  if (!ROUTES[location.hash]) { history.replaceState(null, "", "#/budget"); }
  const route = ROUTES[location.hash];
  document.title = `${route.title} · ${family.name} · SmartFamily`;

  const page = el("main", { class: "page", id: "main" });
  mount(app,
    el("header", { class: "topbar" },
      el("div", { class: "topbar-inner" },
        el("a", { class: "brand", href: "#/budget" },
          el("span", { class: "brand-mark", "aria-hidden": "true" }, "SF"),
          el("span", { class: "brand-text" }, el("span", { class: "brand-name" }, "SmartFamily"), el("span", { class: "brand-family" }, family.name)),
        ),
        el("nav", { class: "nav", "aria-label": "Розділи" },
          Object.entries(ROUTES).map(([hash, r]) =>
            el("a", { href: hash, "aria-current": hash === location.hash ? "page" : null }, r.title)),
        ),
        el("div", { class: "user" },
          el("span", { class: "user-name" }, profile.full_name),
          el("button", { class: "btn btn-small btn-quiet", type: "button", onclick: logout }, "Вийти"),
        ),
      ),
    ),
    page,
  );
  route.view(page, { profile, family });
}

window.addEventListener("hashchange", () => { if (profile && family) render(); });

// Tokens live 60 minutes: renew while the user is active so the page doesn't log them out mid-task.
setInterval(async () => {
  const left = session.secondsLeft();
  if (left === null || left > REFRESH_BEFORE) return;
  try {
    const token = await users.refresh();
    session.set(token.access_token);
  } catch { /* the next request will report it */ }
}, 60_000);

boot();
