// Calls to the three services through the gateway: /api/<service>/<path>.
// The JWT from user-service is kept in localStorage and sent to every service.

const TOKEN_KEY = "smartfamily.token";
const SERVICE_NAMES = { user: "Сервіс користувачів", budget: "Сервіс бюджету", shopping: "Сервіс покупок" };

export class ApiError extends Error {
  constructor(status, message, service) {
    super(message);
    this.status = status;
    this.service = service;
  }
}

let expiredHandler = () => {};
// Fallback when localStorage is blocked (some private modes): the token then lasts for this page only.
let memoryToken = null;

/** The token's claims (sub, family_id, role, exp), or null if unreadable. Not verified:
 * only the services can check the signature. Used for display and the expiry timer. */
function decode(token) {
  try {
    const part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    return JSON.parse(atob(part.padEnd(Math.ceil(part.length / 4) * 4, "=")));
  } catch {
    return null;
  }
}

/** Seconds until the token expires (negative if expired, null if unreadable). */
function secondsLeft(token) {
  const exp = decode(token)?.exp;
  return typeof exp === "number" ? exp - Date.now() / 1000 : null;
}

export const session = {
  /** The token, or null if there is none or it has (almost) expired. */
  current() {
    let token = memoryToken;
    try { token = localStorage.getItem(TOKEN_KEY) ?? memoryToken; } catch { /* blocked */ }
    const left = token ? secondsLeft(token) : null;
    return left !== null && left > 5 ? token : null;
  },
  secondsLeft() {
    const token = this.current();
    return token ? secondsLeft(token) : null;
  },
  /** Who the token is for: { sub, family_id, role }, or null. */
  claims() {
    const token = this.current();
    return token ? decode(token) : null;
  },
  set(token) {
    memoryToken = token;
    try { localStorage.setItem(TOKEN_KEY, token); } catch { /* blocked */ }
  },
  clear() {
    memoryToken = null;
    try { localStorage.removeItem(TOKEN_KEY); } catch { /* blocked */ }
  },
  /** Called when a service answers 401 to a request that had a token. */
  onExpired(handler) { expiredHandler = handler; },
};

function describe(status, data, service) {
  if (status === 0 || status >= 500) {
    return `${SERVICE_NAMES[service]} зараз недоступний. Спробуйте ще раз за хвилину.`;
  }
  const detail = data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((e) => `${(e.loc ?? []).filter((p) => p !== "body").join(".")}: ${e.msg}`).join("; ");
  }
  return `Помилка ${status}`;
}

async function request(service, path, { method = "GET", body, auth = true } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const token = auth ? session.current() : null;
  if (token) headers.Authorization = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(`/api/${service}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, describe(0, null, service), service);
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && token) {
      session.clear();
      expiredHandler(typeof data?.detail === "string" ? data.detail : "");
    }
    throw new ApiError(response.status, describe(response.status, data, service), service);
  }
  return data;
}

const q = (params) => {
  const s = new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== "")).toString();
  return s ? `?${s}` : "";
};

export const users = {
  register: (data) => request("user", "/auth/register", { method: "POST", body: data, auth: false }),
  login: (data) => request("user", "/auth/login", { method: "POST", body: data, auth: false }),
  refresh: () => request("user", "/auth/refresh", { method: "POST" }),
  me: () => request("user", "/users/me"),
  createFamily: (name) => request("user", "/families", { method: "POST", body: { name } }),
  joinFamily: (code) => request("user", "/families/join", { method: "POST", body: { code } }),
  family: () => request("user", "/families/me"),
  members: () => request("user", "/families/me/members"),
  createInvite: () => request("user", "/families/me/invites", { method: "POST", body: {} }),
};

export const budget = {
  list: () => request("budget", "/budgets"),
  create: (data) => request("budget", "/budgets", { method: "POST", body: data }),
  report: (id) => request("budget", `/budgets/${id}/report`),
  addCategory: (id, data) => request("budget", `/budgets/${id}/categories`, { method: "POST", body: data }),
  expenses: (id, params = {}) => request("budget", `/budgets/${id}/expenses${q(params)}`),
  addExpense: (id, data) => request("budget", `/budgets/${id}/expenses`, { method: "POST", body: data }),
  updateExpense: (id, expenseId, data) =>
    request("budget", `/budgets/${id}/expenses/${expenseId}`, { method: "PATCH", body: data }),
  audit: (id, params = {}) => request("budget", `/budgets/${id}/audit${q(params)}`),
  deleteExpense: (id, expenseId) => request("budget", `/budgets/${id}/expenses/${expenseId}`, { method: "DELETE" }),
  planned: (id, params = {}) => request("budget", `/budgets/${id}/planned-expenses${q(params)}`),
  addPlanned: (id, data) => request("budget", `/budgets/${id}/planned-expenses`, { method: "POST", body: data }),
  payPlanned: (id, planned) =>
    request("budget", `/budgets/${id}/planned-expenses/${planned.id}/pay`, { method: "POST", body: { version: planned.version } }),
  skipPlanned: (id, planned) =>
    request("budget", `/budgets/${id}/planned-expenses/${planned.id}/skip`, { method: "POST", body: { version: planned.version } }),
};
