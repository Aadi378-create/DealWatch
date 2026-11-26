const byId = (id) => document.getElementById(id);
const category = byId("category");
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

function updateFields() {
  for (const option of provider.options) {
    option.hidden = option.disabled = option.dataset.category !== category.value;
  }
  if (provider.selectedOptions[0]?.disabled || !provider.value) {
    provider.value = [...provider.options].find((option) => !option.disabled).value;
  }
  const dineout = provider.selectedOptions[0].dataset.kind === "dineout";
  byId("booking-fields").hidden = byId("booking-fields").disabled = !dineout;
  byId("checkout-fields").hidden = byId("checkout-fields").disabled = dineout;
  byId("outlet-label").textContent = {
    food: "Restaurant branch ID", clothing: "Product ID", grocery: "Store ID",
  }[category.value];
  byId("context-label").textContent = dineout ? "Search area reference" : "Variant or basket reference";
}

async function api(active, path, { method = "GET", body } = {}) {
  const response = await fetch(path, {
    method,
    headers: {
      Authorization: `Bearer ${await active.getToken()}`,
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

async function refresh(active) {
  try {
    const [watches, inbox] = await Promise.all([
      api(active, "/api/watches"),
      api(active, "/api/alerts"),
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
    if (session === active) status.textContent = error.message;
  }
}

category.addEventListener("change", updateFields);
provider.addEventListener("change", updateFields);
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const active = session;
  if (!active) return;
  const submit = form.querySelector("button");
  const dineout = provider.selectedOptions[0].dataset.kind === "dineout";
  const inputRules = dineout
    ? { max_booking_fee_paise: "max-fee", min_discount_bps: "min-discount" }
    : { max_total_paise: "max-total", min_history_drop_bps: "min-history" };
  const rules = Object.fromEntries(
    Object.entries(inputRules)
      .filter(([, id]) => byId(id).value !== "")
      .map(([rule, id]) => [rule, Math.round(byId(id).valueAsNumber * 100)]),
  );
  if (!Object.keys(rules).length) {
    status.textContent = "Enter at least one alert threshold.";
    return;
  }
  submit.disabled = true;
  status.textContent = "";
  try {
    await api(active, "/api/watches", {
      method: "POST",
      body: {
        scope: {
          provider: provider.value, outlet: byId("outlet").value.trim(), context: byId("context").value.trim(),
        },
        ...rules,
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
    void refresh(session);
  },
  disconnect() {
    session = undefined;
    selectedWatch = undefined;
    status.textContent = "";
    history.hidden = true;
    series.replaceChildren();
    saved.replaceChildren();
    alerts.replaceChildren();
    form.reset();
    updateFields();
  },
};
