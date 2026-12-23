// Small helpers for building the page. Text always goes in as text nodes, never
// as HTML, so names and descriptions typed by users can't inject markup.

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props ?? {})) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value") node.value = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

export function mount(container, ...nodes) {
  container.replaceChildren(...nodes.filter((node) => node != null && node !== false));
}

// --- Formatting --------------------------------------------------------------

const moneyFormats = new Map();
export function money(amount, currency = "UAH") {
  if (!moneyFormats.has(currency)) {
    moneyFormats.set(currency, new Intl.NumberFormat("uk-UA", { style: "currency", currency }));
  }
  return moneyFormats.get(currency).format(Number(amount));
}

const dayFormat = new Intl.DateTimeFormat("uk-UA", { day: "numeric", month: "short" });
const fullDateFormat = new Intl.DateTimeFormat("uk-UA", { day: "numeric", month: "long", year: "numeric" });
const dateTimeFormat = new Intl.DateTimeFormat("uk-UA", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

/** "2026-12-05" (a date without time) as a local date, not shifted by the timezone. */
export function parseDay(value) {
  const [y, m, d] = value.split("-").map(Number);
  return new Date(y, m - 1, d);
}
export const shortDay = (value) => dayFormat.format(typeof value === "string" && value.length === 10 ? parseDay(value) : new Date(value));
export const longDay = (value) => fullDateFormat.format(parseDay(value));
export const dateTime = (value) => dateTimeFormat.format(new Date(value));

/** Today as "YYYY-MM-DD" in the user's timezone. */
export function todayISO(date = new Date()) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** "450,5" or "450.50" -> "450.50"; null if it isn't a positive amount with at most 2 decimals. */
export function parseAmount(text) {
  const value = String(text).trim().replace(/\s/g, "").replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(value) || Number(value) <= 0) return null;
  return Number(value).toFixed(2);
}

const percentFormat = new Intl.NumberFormat("uk-UA", { maximumFractionDigits: 1 });
/** 59.5 -> "59,5%" */
export const percent = (value) => `${percentFormat.format(value)}%`;

export function percentWidth(percent) {
  return `${Math.max(0, Math.min(100, percent))}%`;
}

// --- Feedback ----------------------------------------------------------------

export function toast(message, kind = "info") {
  const box = document.getElementById("toasts");
  const item = el("div", { class: `toast ${kind === "error" ? "error" : ""}` }, message);
  box.append(item);
  setTimeout(() => item.remove(), kind === "error" ? 6000 : 3500);
}

/**
 * Runs a form submit: disables the button, shows the busy label, puts an error
 * message into the form's .form-error box. Returns true if `action` succeeded.
 */
export async function submitting(form, busyLabel, action) {
  const button = form.querySelector('button[type="submit"]');
  const errorBox = form.querySelector(".form-error");
  const label = button?.textContent;
  if (button) { button.disabled = true; button.textContent = busyLabel; }
  if (errorBox) errorBox.textContent = "";
  try {
    await action();
    return true;
  } catch (error) {
    if (errorBox) errorBox.textContent = error.message;
    else toast(error.message, "error");
    return false;
  } finally {
    if (button && button.isConnected) { button.disabled = false; button.textContent = label; }
  }
}

export function field(label, input, hint) {
  return el("label", { class: "field" }, el("span", {}, label), input, hint ? el("small", {}, hint) : null);
}

export function errorBox(message, onRetry) {
  return el("div", { class: "card error-box", role: "alert" },
    el("p", {}, message),
    onRetry ? el("button", { class: "btn", type: "button", onclick: onRetry }, "Спробувати ще раз") : null,
  );
}

export function loading(text = "Завантаження…") {
  return el("p", { class: "page-status", "aria-busy": "true" }, text);
}

/** A progress bar for "used percent" (0..∞): warn from 80%, over above 100%; `neutral` for shares. */
export function meter(percent, { thin = false, label, neutral = false } = {}) {
  const state = neutral ? "" : percent > 100 ? "over" : percent >= 80 ? "warn" : "";
  const bar = el("span");
  bar.style.setProperty("width", percentWidth(percent));
  return el("div", {
    class: `meter ${thin ? "thin" : ""} ${state}`,
    role: "progressbar",
    "aria-valuemin": "0",
    "aria-valuemax": "100",
    "aria-valuenow": String(Math.round(Math.min(percent, 100))),
    "aria-label": label,
  }, bar);
}
