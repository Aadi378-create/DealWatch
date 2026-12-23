import { isForeground, onForeground } from "./foreground.js";
const byId = (id) => document.getElementById(id);
const provider = byId("provider");
const form = byId("watch-form");
const status = byId("watch-status");
const saved = byId("watches");
const alerts = byId("alerts");
const history = byId("history");
const series = byId("history-series");
const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
let session;
let selectedWatch;
let backgroundRefresh = null;
let activeRefreshes = 0;
let foregroundRefreshPending = false;

function updateFields() {
  const sample = byId("sample-fields");
  const hasSample = Boolean(sample && provider.value === "swiggy-food");
  if (sample) sample.hidden = sample.disabled = !hasSample;
  byId("platform-status").textContent = hasSample
    ? "Sample offers for local testing."
    : "Live monitoring is not connected yet.";
  status.textContent = "";
}

async function api(active, path, { method = "GET", body, background = false } = {}) {
  const token = await active.getToken();
  if (background && (!isForeground() || session !== active)) throw new DOMException("Refresh paused", "AbortError");
  const response = await fetch(path, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 204) return null;
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed.");
  return result;
}

function textElement(tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

function button(text, onClick) {
  const element = textElement("button", text);
  element.type = "button";
  element.addEventListener("click", onClick);
  return element;
}

function list(container, rows, empty, render) {
  container.replaceChildren(...(rows.length ? rows.map(render) : [textElement("li", empty)]));
}

async function showHistory(active, watch) {
  selectedWatch = watch.id;
  history.hidden = false;
  series.replaceChildren(textElement("p", "Loading price history…"));
  try {
    const points = await api(active, `/api/watches/${watch.id}/history`);
    if (session !== active || selectedWatch !== watch.id) return;
    const groups = new Map();
    for (const point of points) {
      const key = JSON.stringify([point.source, point.price_key]);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(point);
    }
    series.replaceChildren();
    for (const group of groups.values()) {
      series.append(textElement("h3", `${group[0].price_key} · ${group[0].source}`));
      const maximum = Math.max(1, ...group.map((point) => point.payable_paise));
      const rows = document.createElement("ul");
      rows.className = "price-chart";
      for (const point of group) {
        const price = money.format(point.payable_paise / 100);
        const row = document.createElement("li");
        const bar = document.createElement("meter");
        bar.max = maximum;
        bar.value = point.payable_paise;
        bar.setAttribute("aria-label", `${point.date}: ${price}`);
        row.append(textElement("span", point.date), bar, textElement("span", price));
        rows.append(row);
      }
      series.append(rows);
    }
    if (!points.length) series.append(textElement("p", "No checkout prices have been recorded yet."));
  } catch (error) {
    if (session === active && selectedWatch === watch.id) {
      series.replaceChildren(textElement("p", error.message));
    }
  }
}

async function refresh(active, background = false) {
  if (background && !isForeground()) return;
  activeRefreshes++;
  try {
    const [watches, inbox] = await Promise.all([
      api(active, "/api/watches", { background }),
      api(active, "/api/alerts", { background }),
    ]);
    if (session !== active) return;
    byId("summary").textContent = `${watches.length} saved ${watches.length === 1 ? "watch" : "watches"}`;
    list(saved, watches, "No watches yet.", (watch) => {
      const row = textElement("li", `${watch.config.scope.outlet} · ${watch.config.scope.provider}`);
      if (!watch.active) row.append(" · Paused");
      if (watch.last_error) row.append(` · ${watch.last_error}`);
      row.append(" ", button("Price history", () => showHistory(active, watch)));
      row.append(" ", button(watch.active ? "Pause" : "Resume", async (event) => {
        const control = event.currentTarget;
        control.disabled = true;
        try {
          await api(active, `/api/watches/${watch.id}`, {
            method: "PATCH", body: { active: !watch.active },
          });
          await refresh(active);
        } catch (error) {
          if (session === active) status.textContent = error.message;
        } finally {
          control.disabled = false;
        }
      }));
      return row;
    });
    list(alerts, inbox, "No unread alerts.", ({ payload }) => {
      const evidence = payload.history;
      const parts = [payload.offer.title, payload.scope.provider, payload.source];
      if (payload.offer.quote) parts.push(money.format(payload.offer.quote.payable_paise / 100));
      if (evidence?.status === "below_typical") parts.push(`${evidence.drop_bps / 100}% below typical`);
      if (evidence?.status === "at_or_above_typical") parts.push("At or above typical price");
      if (evidence?.status === "insufficient_history") parts.push("Price history uncertain");
      if (Date.parse(payload.expires_at) <= Date.now()) parts.push("Expired");
      return textElement("li", parts.join(" · "));
    });
  } catch (error) {
    if (session === active && !(background && error.name === "AbortError")) status.textContent = error.message;
  } finally {
    activeRefreshes--;
    if (foregroundRefreshPending && !backgroundRefresh && !activeRefreshes) requestForegroundRefresh();
  }
}

// DealWatch has no periodic browser fetch loop. Refresh once after a real
// transition to foreground, coalescing it with any refresh already in flight.
function requestForegroundRefresh() {
  if (!session || !isForeground()) return;
  if (backgroundRefresh || activeRefreshes) { foregroundRefreshPending = true; return; }
  foregroundRefreshPending = false;
  const active = session;
  backgroundRefresh = refresh(active, true).finally(() => {
    backgroundRefresh = null;
    if (foregroundRefreshPending) requestForegroundRefresh();
  });
}
onForeground(requestForegroundRefresh);

const deletion = byId("delete-watch-data");
const deletionStatus = byId("delete-watch-status");
deletion.addEventListener("click", async () => {
  const active = session;
  if (!active || deletion.disabled || !window.confirm(
    "Delete all saved watches and their associated alerts and price history? This cannot be undone."
  )) return;
  deletion.disabled = true;
  deletionStatus.textContent = "";
  try {
    await api(active, "/api/account/watch-data", { method: "DELETE", body: { confirm: true } });
    if (session !== active) return;
    selectedWatch = undefined;
    history.hidden = true;
    series.replaceChildren();
    deletionStatus.textContent = "Saved watch data removed from the active database.";
    await refresh(active);
  } catch (error) {
    if (session === active) deletionStatus.textContent = error.message;
  } finally {
    deletion.disabled = false;
  }
});
provider.addEventListener("change", updateFields);
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const active = session;
  const sample = byId("sample-fields");
  if (!active || !sample || sample.disabled) return;
  const submit = sample.querySelector("button");
  if (submit.disabled) return;
  submit.disabled = true;
  status.textContent = "";
  try {
    await api(active, "/api/watches", {
      method: "POST",
      body: {
        scope: {
          provider: "swiggy-food", outlet: "test-branch", context: "basket-1",
        },
        max_total_paise: Number(byId("max-total").value),
      },
    });
    if (session === active) {
      status.textContent = "Watch saved.";
      await refresh(active);
    }
  } catch (error) {
    if (session === active) status.textContent = error.message;
  } finally {
    submit.disabled = false;
  }
});
updateFields();

export const watchlist = {
  connect(getToken, uid) {
    if (session?.uid === uid) return;
    session = { getToken, uid };
    requestForegroundRefresh();
  },
  disconnect() {
    session = undefined;
    foregroundRefreshPending = false;
    selectedWatch = undefined;
    status.textContent = "";
    deletionStatus.textContent = "";
    history.hidden = true;
    series.replaceChildren();
    saved.replaceChildren();
    alerts.replaceChildren();
    form.reset();
    updateFields();
  },
};
