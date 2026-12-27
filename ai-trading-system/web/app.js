// ATS — panel (bez zależności zewnętrznych; CSP: tylko 'self').
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nf = (d = 2) => new Intl.NumberFormat("pl-PL", { minimumFractionDigits: d, maximumFractionDigits: d });
const money = (v, ccy, d = 2) => (v == null ? "—" : `${nf(d).format(v)} ${ccy}`);
const pct = (v, d = 2, sign = true) => { if (v == null || !isFinite(v)) return "—"; if (Math.abs(v * 100) < 0.5 * 10 ** -d) v = 0; return `${sign && v > 0 ? "+" : ""}${nf(d).format(v * 100)}%`; };
const cls = (v) => (v == null ? "" : v > 0 ? "good" : v < 0 ? "bad" : "");
const dateTime = (s) => (s ? new Date(s).toLocaleString("pl-PL", { dateStyle: "short", timeStyle: "short" }) : "—");

const STATUS_PL = {
  PENDING_APPROVAL: ["Do zatwierdzenia", "warn"], APPROVED: ["Zatwierdzona", ""], EXECUTED: ["Zrealizowana", "good"],
  NO_ACTION: ["Bez działania", ""], BLOCKED_BY_RISK: ["Zablokowana (ryzyko)", "bad"], BLOCKED: ["Zablokowana", "bad"],
  REJECTED: ["Odrzucona", ""], EXPIRED: ["Wygasła", ""], RESEARCH_ONLY: ["Tylko analiza", ""], ANALYZING: ["Analiza…", ""],
  FILLED: ["Wykonane", "good"], SUBMITTED: ["Przyjęte", ""], PARTIALLY_FILLED: ["Częściowo", "warn"], CANCELED: ["Anulowane", ""],
  UNKNOWN: ["Nieznany status", "bad"], SUBMITTING: ["Wysyłanie", "warn"],
};
const pill = (st) => { const [t, c] = STATUS_PL[st] || [st, ""]; return `<span class="pill ${c}">${esc(t)}</span>`; };
const ACTION_PL = { BUY: "KUP", SELL: "SPRZEDAJ", HOLD: "TRZYMAJ / BRAK" };
const AGENT_PL = { fundamental: "Analityk fundamentalny", technical: "Analityk techniczny", news: "Analityk wiadomości", sentiment: "Analityk sentymentu" };

const state = { status: null, portfolio: null };

async function api(path, opts = {}) {
  const r = await fetch(path, { credentials: "same-origin", ...opts,
    headers: { "Content-Type": "application/json", "X-ATS-Request": "1", ...(opts.headers || {}) } });
  if (r.status === 401) { showLogin(); throw new Error("Wymagane logowanie"); }
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : null;
  if (!r.ok) throw new Error(data?.detail || `Błąd ${r.status}`);
  return data;
}
const post = (p, body) => api(p, { method: "POST", body: JSON.stringify(body || {}) });

function toast(msg) {
  const t = document.createElement("div"); t.className = "toast"; t.textContent = msg; document.body.append(t);
  setTimeout(() => t.remove(), 4000);
}

// ---------------- motyw ----------------
function initTheme() {
  const saved = localStorage.getItem("ats-theme");
  if (saved) document.documentElement.dataset.theme = saved;
  $("#theme-btn").onclick = () => {
    const dark = matchMedia("(prefers-color-scheme: dark)").matches;
    const cur = document.documentElement.dataset.theme || (dark ? "dark" : "light");
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next; localStorage.setItem("ats-theme", next);
    renderCharts();
  };
}

// ---------------- logowanie ----------------
function showLogin() { $("#app").classList.add("hidden"); $("#login-view").classList.remove("hidden"); }
function showApp() { $("#login-view").classList.add("hidden"); $("#app").classList.remove("hidden"); }
$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  try {
    await post("/api/login", Object.fromEntries(f));
    e.target.reset(); $("#login-error").textContent = ""; showApp(); await refreshAll();
  } catch (err) { $("#login-error").textContent = err.message; }
});

// ---------------- nawigacja ----------------
let currentView = "overview";
$$("nav.tabs button").forEach((b) => b.addEventListener("click", () => {
  $$("nav.tabs button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
  $$("section.view").forEach((s) => s.classList.add("hidden"));
  currentView = b.dataset.view; $(`#view-${currentView}`).classList.remove("hidden");
  loadView(currentView);
}));

// ---------------- wykres liniowy (SVG, hover z krzyżem) ----------------
function lineChart(el, series, { log = false, height = 280, fmt = (v) => nf(1).format(v) } = {}) {
  el.innerHTML = "";
  const pts = series.flatMap((s) => s.points);
  if (pts.length < 2) return;
  const W = Math.max(el.clientWidth, 320), H = height, m = { l: 52, r: 16, t: 10, b: 26 };
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]).filter((v) => v > 0 || !log);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const tY = (v) => (log ? Math.log10(v) : v);
  let y0 = Math.min(...ys.map(tY)), y1 = Math.max(...ys.map(tY));
  if (y0 === y1) { y0 -= 1; y1 += 1; }
  const pad = (y1 - y0) * 0.06; y0 -= pad; y1 += pad;
  const X = (t) => m.l + ((t - x0) / (x1 - x0)) * (W - m.l - m.r);
  const Y = (v) => m.t + (1 - (tY(v) - y0) / (y1 - y0)) * (H - m.t - m.b);
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg"); svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Wykres liniowy: " + series.map((s) => s.name).join(", "));
  const add = (tag, attrs, parent = svg) => { const n = document.createElementNS(ns, tag); for (const k in attrs) n.setAttribute(k, attrs[k]); parent.append(n); return n; };
  // osie i siatka (recesywne)
  const g = add("g", { class: "axis" });
  const ticks = 5;
  for (let i = 0; i <= ticks; i++) {
    const v = y0 + ((y1 - y0) * i) / ticks, val = log ? 10 ** v : v, y = Y(val);
    add("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, class: "gridline" }, g);
    const t = add("text", { x: m.l - 8, y: y + 4, "text-anchor": "end" }, g); t.textContent = fmt(val);
  }
  const span = x1 - x0, years = span / 3.15e10;
  const nX = Math.min(6, Math.max(2, Math.floor(W / 120)));
  for (let i = 0; i <= nX; i++) {
    const t = x0 + (span * i) / nX, d = new Date(t);
    const tx = add("text", { x: X(t), y: H - 6, "text-anchor": i === 0 ? "start" : i === nX ? "end" : "middle" }, g);
    tx.textContent = years > 3 ? d.getFullYear() : d.toLocaleDateString("pl-PL", { day: "numeric", month: "short", ...(years > 0.9 ? { year: "2-digit" } : {}) });
  }
  add("line", { x1: m.l, x2: W - m.r, y1: H - m.b, y2: H - m.b, class: "baseline" });
  series.forEach((s, i) => {
    const d = s.points.filter((p) => !log || p[1] > 0).map((p, j) => `${j ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
    const path = add("path", { d, class: "series" }); path.style.stroke = `var(--series-${(s.slot ?? i) + 1})`;
  });
  // warstwa hover
  const cross = add("line", { y1: m.t, y2: H - m.b, class: "crosshair", visibility: "hidden" });
  const dots = series.map((s, i) => { const c = add("circle", { r: 4, visibility: "hidden" }); c.style.fill = `var(--series-${(s.slot ?? i) + 1})`; c.style.stroke = "var(--surface)"; c.style.strokeWidth = "2"; return c; });
  const hit = add("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, class: "hit" });
  const tip = document.createElement("div"); tip.className = "tooltip hidden"; el.append(svg, tip);
  const nearest = (arr, t) => { let lo = 0, hi = arr.length - 1; while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (arr[mid][0] < t) lo = mid; else hi = mid; } return Math.abs(arr[lo][0] - t) < Math.abs(arr[hi][0] - t) ? arr[lo] : arr[hi]; };
  const move = (ev) => {
    const r = svg.getBoundingClientRect(), sx = ((ev.clientX - r.left) / r.width) * W;
    const t = x0 + ((sx - m.l) / (W - m.l - m.r)) * span;
    cross.setAttribute("x1", X(t)); cross.setAttribute("x2", X(t)); cross.setAttribute("visibility", "visible");
    let rows = "", when = null;
    series.forEach((s, i) => { if (!s.points.length) return; const p = nearest(s.points, t); when = when || p[0];
      dots[i].setAttribute("cx", X(p[0])); dots[i].setAttribute("cy", Y(p[1])); dots[i].setAttribute("visibility", "visible");
      rows += `<div class="row"><span><span class="swatch" data-slot="${(s.slot ?? i) + 1}"></span> ${esc(s.name)}</span><b class="num">${esc(fmt(p[1]))}</b></div>`; });
    tip.innerHTML = `<div class="tiny">${new Date(when).toLocaleDateString("pl-PL")}</div>${rows}`;
    $$(".swatch", tip).forEach((sw) => (sw.style.background = `var(--series-${sw.dataset.slot})`));
    tip.classList.remove("hidden");
    const left = Math.min((X(t) / W) * r.width + 12, r.width - tip.offsetWidth - 4);
    tip.style.left = `${Math.max(0, left)}px`; tip.style.top = "8px";
  };
  hit.addEventListener("pointermove", move);
  hit.addEventListener("pointerleave", () => { tip.classList.add("hidden"); cross.setAttribute("visibility", "hidden"); dots.forEach((d) => d.setAttribute("visibility", "hidden")); });
  if (series.length > 1) {
    const lg = document.createElement("div"); lg.className = "legend";
    lg.innerHTML = series.map((s, i) => `<span><span class="swatch" data-slot="${(s.slot ?? i) + 1}"></span>${esc(s.name)}</span>`).join("");
    $$(".swatch", lg).forEach((sw) => (sw.style.background = `var(--series-${sw.dataset.slot})`));
    el.prepend(lg);
  }
}

// ---------------- dane ----------------
async function loadStatus() {
  const s = await api("/api/status"); state.status = s;
  const bar = $("#mode-bar");
  bar.className = "mode-bar " + (s.is_live ? "live" : s.mode === "RESEARCH" ? "research" : "paper");
  $("#mode-text").textContent = `${s.is_live ? "PIENIĄDZE RZECZYWISTE" : s.mode === "RESEARCH" ? "TRYB ANALIZY — BEZ TRANSAKCJI" : "PIENIĄDZE WIRTUALNE"} · ${s.mode === "PAPER" ? "Paper trading" : s.mode_label}`;
  $("#env-pill").textContent = `${s.env === "prod" ? "Produkcja" : "Środowisko testowe"} · ${s.broker}`;
  const kb = $("#kill-btn"); kb.classList.toggle("active", s.kill_switch); kb.innerHTML = s.kill_switch ? `<span class="long">KILL SWITCH AKTYWNY</span><span class="short">STOP ●</span>` : `<span class="long">STOP — KILL SWITCH</span><span class="short">STOP</span>`;
  const alerts = [];
  if (s.demo_data) alerts.push(`<div class="alert warn"><b>DANE DEMONSTRACYJNE.</b> Notowania i historia są syntetyczne (podgląd panelu bez kluczy API). Nie odzwierciedlają rynku.</div>`);
  if (s.kill_switch) alerts.push(`<div class="alert bad"><b>KILL SWITCH aktywny.</b> Składanie nowych zleceń jest zablokowane. Zwolnienie: zakładka „Tryb pracy” (wymaga 2FA).</div>`);
  if (s.halt?.active) alerts.push(`<div class="alert warn"><b>Handel wstrzymany automatycznie:</b> ${esc(s.halt.reason)}. Wznowienie wymaga 2FA.</div>`);
  if (s.heartbeat && Date.now() - new Date(s.heartbeat).getTime() > 10 * 60e3) alerts.push(`<div class="alert warn">Harmonogram nie odpowiada od ${dateTime(s.heartbeat)}.</div>`);
  $("#alerts").innerHTML = alerts.join("");
  $("#mode-desc").textContent = `Aktualnie: ${s.mode_label}.`;
  $("#mode-select").value = s.mode;
  $("#live-gate").textContent = s.live_enabled_on_server ? "Serwer dopuszcza handel rzeczywisty (wymagane 2FA i fraza)."
    : "Serwer NIE dopuszcza handlu rzeczywistego (ATS_ENV/ATS_LIVE_TRADING_ENABLED). Tryby LIVE są zablokowane.";
  $("#mode-confirm").placeholder = s.confirmation_phrase;
  $("#mandate-status").innerHTML = s.mandate.valid ? `<span class="pill good">Mandat ważny</span>` : `<span class="pill">${esc(s.mandate.reason)}</span>`;
  $("#halt-status").textContent = `Kill switch: ${s.kill_switch ? "AKTYWNY" : "nieaktywny"} · Wstrzymanie automatyczne: ${s.halt?.active ? "TAK — " + s.halt.reason : "nie"}`;
  $("#s-llm").textContent = money(s.llm.month_usd, "USD");
  llmState(s.llm);
  $("#s-llm-sub").textContent = `budżet ${money(s.llm.budget_usd, "USD", 0)} · ${s.llm.enabled ? s.llm.model : "AI wyłączone — tryb ilościowy"}`;
}

const both = (v, p) => [money(v, p.currency), p.fx_pln ? money(v * p.fx_pln, "PLN") : "kurs PLN niedostępny"];

async function loadPortfolio() {
  let p;
  try { p = await api("/api/portfolio"); } catch (e) { $("#s-equity").textContent = "—"; $("#s-equity-pln").textContent = e.message; return; }
  state.portfolio = p;
  [["equity", p.equity], ["invested", p.invested], ["cash", p.cash], ["pnl", p.pnl]].forEach(([k, v]) => {
    const [, b] = both(v, p); const el = $(`#s-${k}`); el.textContent = v == null ? "—" : nf().format(v);
    if (v != null) { const c = document.createElement("span"); c.className = "cur"; c.textContent = p.currency; el.append(c); } $(`#s-${k}-pln`).textContent = b + (k === "pnl" ? ` · ${pct(p.pnl_pct)}` : "");
  });
  $("#s-pnl").className = "value num " + cls(p.pnl);
  for (const k of ["day", "week", "month", "year"]) { const el = $(`#p-${k}`); el.textContent = pct(p.performance[k]); el.className = "value num " + cls(p.performance[k]); }
  $("#s-costs").textContent = money(p.costs.commission + p.costs.fx, p.currency);
  $("#s-costs-sub").textContent = `prowizje ${money(p.costs.commission, p.currency)} · przewalutowanie ${money(p.costs.fx, p.currency)}`;
  $("#positions-table").innerHTML = p.positions.length ? `<table><thead><tr><th>Instrument</th><th>Sektor</th><th class="r">Ilość</th><th class="r">Śr. cena</th><th class="r">Kurs</th><th class="r">Wartość</th><th class="r">Wartość PLN</th><th class="r">Udział</th><th class="r">Wynik</th></tr></thead><tbody>${
    p.positions.map((x) => `<tr><td><b>${esc(x.symbol)}</b></td><td class="muted">${esc(x.sector)}</td><td class="r">${nf(0).format(x.quantity)}</td><td class="r">${nf().format(x.avg_price)}</td><td class="r">${nf().format(x.price)}</td><td class="r">${money(x.value, p.currency)}</td><td class="r">${p.fx_pln ? money(x.value * p.fx_pln, "PLN") : "—"}</td><td class="r">${pct(x.weight, 1, false)}</td><td class="r ${cls(x.pnl)}">${money(x.pnl, p.currency)}<br><span class="small">${pct(x.pnl_pct)}</span></td></tr>`).join("")
  }</tbody></table>` : `<p class="muted">Brak otwartych pozycji.</p>`;
  $("#open-orders").innerHTML = p.open_orders.length ? `<table><thead><tr><th>Instrument</th><th>Strona</th><th>Typ</th><th class="r">Ilość</th></tr></thead><tbody>${
    p.open_orders.map((o) => `<tr><td>${esc(o.symbol)}</td><td>${esc(o.side)}</td><td>${esc(o.type || "")}</td><td class="r">${esc(o.qty)}</td></tr>`).join("")}</tbody></table>` : `<p class="muted">Brak.</p>`;
}

let eqData = null, btData = null;
async function loadEquity() { eqData = await api("/api/equity-history"); renderEquity(); }
function renderEquity() {
  const el = $("#equity-chart"); if (!eqData) return;
  const pts = eqData.points;
  if (pts.length < 2) { el.innerHTML = ""; $("#equity-empty").textContent = "Wykres pojawi się po zebraniu pierwszych odczytów wartości portfela (co 5 minut w czasie sesji)."; return; }
  $("#equity-empty").textContent = "";
  const base = pts[0].equity, ser = [{ name: "Portfel", slot: 0, points: pts.map((p) => [new Date(p.ts).getTime(), (p.equity / base) * 100]) }];
  eqData.benchmarks.forEach((b, i) => {
    const bp = pts.filter((p) => p.benchmark?.[b.symbol]); if (bp.length < 2) return;
    const b0 = bp[0].benchmark[b.symbol];
    ser.push({ name: b.name, slot: i + 1, points: bp.map((p) => [new Date(p.ts).getTime(), (p.benchmark[b.symbol] / b0) * 100]) });
  });
  lineChart(el, ser, { fmt: (v) => nf(1).format(v) });
}

async function loadRecentProposals() {
  const rows = await api("/api/proposals?limit=8");
  $("#recent-proposals").innerHTML = proposalsTable(rows);
  bindProposalRows($("#recent-proposals"));
}
function proposalsTable(rows) {
  if (!rows.length) return `<p class="muted">Brak propozycji. Proces decyzyjny uruchamia się codziennie po otwarciu sesji.</p>`;
  return `<table><thead><tr><th>Data</th><th>Instrument</th><th>Decyzja</th><th class="r">Ilość</th><th class="r">Limit</th><th class="r">Stop-loss</th><th class="r">Pewność</th><th>Status</th><th></th></tr></thead><tbody>${
    rows.map((p) => `<tr data-id="${p.id}"><td class="small">${dateTime(p.ts)}</td><td><b>${esc(p.symbol)}</b></td><td><span class="pill ${p.action === "BUY" ? "buy" : p.action === "SELL" ? "sell" : ""}">${esc(ACTION_PL[p.action] || p.action)}</span></td><td class="r">${p.quantity ? nf(0).format(p.quantity) : "—"}</td><td class="r">${p.limit_price ? nf().format(p.limit_price) : "—"}</td><td class="r">${p.stop_loss ? nf().format(p.stop_loss) : "—"}</td><td class="r">${pct(p.confidence, 0, false)}</td><td>${pill(p.status)}</td><td><button class="btn small" data-open="${p.id}">Szczegóły</button></td></tr>`).join("")
  }</tbody></table>`;
}
function bindProposalRows(root) {
  // Cały wiersz otwiera szczegóły (na iPhonie kolumna z przyciskiem bywa poza ekranem).
  $$("tr[data-id]", root).forEach((tr) => { tr.classList.add("clickable"); tr.onclick = (e) => { if (!e.target.closest("button:not([data-open])")) openProposal(tr.dataset.id); }; });
  $$("[data-open]", root).forEach((b) => (b.onclick = (e) => { e.stopPropagation(); openProposal(b.dataset.open); }));
}

function opinionCard(title, o) {
  if (!o) return "";
  const st = o.stance ?? o.overall_strength;
  return `<div class="opinion"><h3><span>${esc(title)}</span>${st != null ? `<span class="stance ${cls(o.stance)}">${o.stance != null ? (o.stance > 0 ? "+" : "") + nf(2).format(o.stance) : "siła " + nf(2).format(st)}</span>` : ""}</h3>
    <p class="small">${esc(o.summary || "")}</p>
    ${o.key_points?.length ? `<ul>${o.key_points.slice(0, 5).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    ${o.arguments?.length ? `<ul>${o.arguments.slice(0, 5).map((x) => `<li>${esc(x.claim)} <span class="tiny">(${nf(2).format(x.strength)})</span></li>`).join("")}</ul>` : ""}
    ${o.risks?.length ? `<p class="tiny">Ryzyka: ${esc(o.risks.slice(0, 3).join("; "))}</p>` : ""}
    ${o.concerns?.length ? `<p class="tiny">Zastrzeżenia: ${esc(o.concerns.slice(0, 3).join("; "))}</p>` : ""}
    ${o.data_gaps?.length ? `<p class="tiny">Luki w danych: ${esc(o.data_gaps.join("; "))}</p>` : ""}
    ${o.confidence != null ? `<p class="tiny">Pewność: ${pct(o.confidence, 0, false)}</p>` : ""}</div>`;
}

async function openProposal(id) {
  const p = await api(`/api/proposals/${id}`);
  const o = p.opinions || {}, live = state.status?.is_live;
  const checks = (p.risk_decision?.checks || []).map((c) => `<tr><td>${c.ok ? "✓" : "✕"}</td><td class="small">${esc(c.name)}</td><td class="small ${c.ok ? "" : "bad"}">${esc(c.detail)}</td></tr>`).join("");
  $("#proposal-body").innerHTML = `
    <div class="row-flex"><h2>${esc(ACTION_PL[p.action] || p.action)} ${esc(p.symbol)}</h2>${pill(p.status)}<span class="spacer"></span><button class="icon" id="dlg-close" aria-label="Zamknij">✕</button></div>
    <p class="small muted">${dateTime(p.ts)} · tryb ${esc(p.mode)} · pewność ${pct(p.confidence, 0, false)}${p.quantity ? ` · ${nf(0).format(p.quantity)} szt. @ ${nf().format(p.limit_price)} ${esc(p.currency)} · stop-loss ${p.stop_loss ? nf().format(p.stop_loss) : "—"} · take-profit ${p.take_profit ? nf().format(p.take_profit) : "—"}` : ""}</p>
    <h3>Uzasadnienie (CIO)</h3><p>${esc(p.rationale).replace(/\n/g, "<br>")}</p>
    ${o.cio?.invalidation?.length ? `<p class="small muted">Teza upada, jeśli: ${esc(o.cio.invalidation.join("; "))}</p>` : ""}
    <h3>Opinie agentów ${o.cio_mode === "quant" ? `<span class="pill">tryb ilościowy (bez AI)</span>` : ""}</h3>
    <div class="opinions">
      ${Object.entries(o.analysts || {}).map(([k, v]) => opinionCard(AGENT_PL[k] || k, v)).join("")}
      ${opinionCard("Analityk makro", o.macro)}${opinionCard("Bull Researcher", o.bull)}${opinionCard("Bear Researcher", o.bear)}
      ${opinionCard("Risk Manager" + (o.risk_manager?.veto ? " — WETO" : ""), o.risk_manager)}${opinionCard("Portfolio Manager", o.portfolio_manager)}
    </div>
    <p class="tiny">Zgodność agentów nie jest gwarancją trafności prognozy.</p>
    ${checks ? `<h3>Kontrole silnika ryzyka (kod)</h3><div class="table-wrap"><table><tbody>${checks}</tbody></table></div>` : ""}
    ${p.status === "PENDING_APPROVAL" ? `<div class="actions">${live ? `<input id="appr-totp" placeholder="Kod 2FA" inputmode="numeric" autocomplete="one-time-code">` : ""}<button class="btn" id="rej-btn">Odrzuć</button><button class="btn primary" id="appr-btn">Zatwierdź ${live ? "(PIENIĄDZE RZECZYWISTE)" : ""}</button></div>` : ""}`;
  const dlg = $("#proposal-dialog"); dlg.showModal();
  $("#dlg-close").onclick = () => dlg.close();
  const done = async (fn) => { try { await fn(); dlg.close(); toast("Zapisano decyzję"); refreshAll(); } catch (e) { toast(e.message); } };
  $("#appr-btn") && ($("#appr-btn").onclick = () => done(() => post(`/api/proposals/${id}/approve`, { totp: $("#appr-totp")?.value })));
  $("#rej-btn") && ($("#rej-btn").onclick = () => done(() => post(`/api/proposals/${id}/reject`, {})));
}

async function loadSymbols() {
  // Lista spółek do analizy; ponawiana przy każdym wejściu w Propozycje (np. gdy API startowało po aktualizacji).
  if ($("#analyze-symbol").options.length) return;
  const syms = await api("/api/universe").catch(() => []);
  $("#analyze-symbol").innerHTML = syms.map((s) => `<option>${esc(s)}</option>`).join("");
}
async function loadProposals() {
  loadSymbols();
  const st = $("#prop-filter").value;
  const rows = await api(`/api/proposals?limit=200${st ? "&status=" + st : ""}`);
  $("#proposals-table").innerHTML = proposalsTable(rows); bindProposalRows($("#proposals-table"));
}
$("#prop-filter").onchange = loadProposals;
$("#analyze-btn").onclick = async () => {
  const b = $("#analyze-btn"), sym = $("#analyze-symbol").value;
  b.disabled = true; b.textContent = "Analiza w toku…";
  try {
    await post("/api/analyze", { symbol: sym });
    toast(`${sym}: analiza uruchomiona — wynik pojawi się na liście za 1–5 min`);
    const t0 = Date.now(), seen = new Set((await api("/api/proposals?limit=20")).map((p) => p.id));
    const poll = setInterval(async () => {
      const rows = await api("/api/proposals?limit=20").catch(() => []);
      const fresh = rows.find((p) => !seen.has(p.id) && p.symbol === sym && p.status !== "ANALYZING");
      if (fresh || Date.now() - t0 > 8 * 60e3) {
        clearInterval(poll); b.disabled = false; b.textContent = "Uruchom analizę";
        if (fresh) toast(`${fresh.symbol}: ${ACTION_PL[fresh.action]} — ${STATUS_PL[fresh.status]?.[0] || fresh.status}`);
        if ($("#proposals-table")) loadProposals();
      }
    }, 15000);
  } catch (e) { toast(e.message); b.disabled = false; b.textContent = "Uruchom analizę"; }
};

async function loadOrders() {
  const rows = await api("/api/orders");
  $("#orders-table").innerHTML = rows.length ? `<table><thead><tr><th>Data</th><th>Instrument</th><th>Strona</th><th>Typ</th><th class="r">Ilość</th><th class="r">Cena</th><th class="r">Prowizja</th><th class="r">Koszt FX</th><th>Status</th><th>Rachunek</th></tr></thead><tbody>${
    rows.map((o) => `<tr><td class="small">${dateTime(o.ts)}</td><td><b>${esc(o.symbol)}</b></td><td>${esc(o.side === "BUY" ? "Kupno" : "Sprzedaż")}</td><td class="small">${esc(o.type)}</td><td class="r">${nf(0).format(o.filled || o.qty)}</td><td class="r">${o.price ? nf().format(o.price) : o.limit ? "lim. " + nf().format(o.limit) : o.stop ? "stop " + nf().format(o.stop) : "—"}</td><td class="r">${money(o.commission, o.currency)}</td><td class="r">${money(o.fx_cost, o.currency)}</td><td>${pill(o.status)}${o.error ? `<div class="tiny">${esc(o.error)}</div>` : ""}</td><td><span class="pill ${o.live ? "bad" : ""}">${o.live ? "RZECZYWISTY" : "wirtualny"}</span></td></tr>`).join("")
  }</tbody></table>` : `<p class="muted">Brak transakcji.</p>`;
}

const LIMIT_PL = {
  "capital.max_investable_capital": "Maks. kapitał inwestycyjny", "capital.min_cash_reserve_pct": "Min. rezerwa gotówkowa (ułamek)",
  "orders.max_order_value": "Maks. wartość pojedynczej transakcji", "orders.max_trades_per_day": "Maks. liczba transakcji dziennie",
  "orders.max_order_pct_of_adv": "Maks. udział w średnim obrocie", "orders.max_price_deviation_pct": "Maks. odchylenie ceny limit",
  "orders.max_notional_mismatch_pct": "Tolerancja błędu ilości", "costs.max_commission_pct": "Limit prowizji (ułamek)",
  "costs.max_fx_cost_pct": "Limit kosztu przewalutowania", "costs.max_total_cost_pct": "Limit łącznych kosztów",
  "exposure.max_position_pct": "Maks. ekspozycja na spółkę", "exposure.max_sector_pct": "Maks. ekspozycja na sektor",
  "exposure.max_positions": "Maks. liczba pozycji", "loss.max_daily_loss_pct": "Maks. dzienna strata", "loss.max_weekly_loss_pct": "Maks. tygodniowa strata",
  "loss.max_drawdown_pct": "Maks. obsunięcie portfela", "exits.require_stop_loss": "Wymagany stop-loss", "exits.default_stop_loss_pct": "Domyślny stop-loss",
  "exits.max_stop_loss_pct": "Maks. odległość stop-loss", "exits.default_take_profit_pct": "Domyślny take-profit",
  "data.max_quote_age_seconds": "Maks. wiek notowania (s)", "approval.proposal_ttl_minutes": "Ważność propozycji (min)",
};

async function loadRisk() {
  const r = await api("/api/risk"), u = r.utilization, a = r.active;
  const bar = (label, v, lim) => { const ratio = Math.max(0, Math.min(1, (v || 0) / lim)); const c = ratio > 0.8 ? "bad" : ratio > 0.5 ? "warn" : "";
    return `<div class="row-flex small"><span>${esc(label)}</span><span class="spacer"></span><span class="num">${pct(v, 2, false)} / ${pct(lim, 1, false)}</span></div><div class="bar-track"><div class="bar-fill ${c}" data-w="${ratio}"></div></div><br>`; };
  $("#risk-util").innerHTML = u.error ? `<p class="bad">${esc(u.error)}</p>` :
    `<p>Poziom ryzyka: <b>${esc(u.risk_level)}</b></p>` + bar("Strata dzienna", Math.max(0, u.daily_loss), a["loss.max_daily_loss_pct"]) + bar("Strata tygodniowa", Math.max(0, u.weekly_loss), a["loss.max_weekly_loss_pct"]) +
    bar("Obsunięcie od szczytu", Math.max(0, u.drawdown), a["loss.max_drawdown_pct"]) + bar("Największa pozycja", u.max_position, a["exposure.max_position_pct"]) +
    Object.entries(u.sectors || {}).map(([k, v]) => bar(`Sektor: ${k}`, v, a["exposure.max_sector_pct"])).join("") +
    `<p class="small muted">Gotówka: ${pct(u.cash_pct, 1, false)} (min ${pct(a["capital.min_cash_reserve_pct"], 0, false)}) · transakcje dziś: ${u.trades_today} / ${a["orders.max_trades_per_day"]}</p>`;
  $$(".bar-fill").forEach((b) => (b.style.width = `${b.dataset.w * 100}%`));
  $("#limits-table").innerHTML = `<table><thead><tr><th>Parametr</th><th class="r">Aktywny</th><th class="r">Sufit (plik)</th></tr></thead><tbody>${
    r.editable.map((k) => { const v = a[k], c = r.ceilings[k];
      const input = typeof v === "boolean" ? `<select name="${esc(k)}"><option value="true" ${v ? "selected" : ""}>tak</option><option value="false" ${!v ? "selected" : ""}>nie</option></select>`
        : `<input name="${esc(k)}" value="${esc(v)}" inputmode="decimal">`;
      return `<tr><td>${esc(LIMIT_PL[k] || k)}<div class="tiny">${esc(k)}</div></td><td class="r">${input}</td><td class="r num">${esc(c)}</td></tr>`; }).join("")
  }</tbody></table>`;
  $("#prohibitions").innerHTML = Object.values(r.hard_prohibitions).map((x) => `<span class="pill bad">✕ ${esc(x)}</span>`).join("");
  $("#s-risk").textContent = u.risk_level || "—";
  $("#s-risk-sub").textContent = u.error ? u.error : `obsunięcie ${pct(Math.max(0, u.drawdown || 0), 1, false)} · strata dzienna ${pct(Math.max(0, u.daily_loss || 0), 2, false)}`;
}
$("#limits-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const values = {}, totp = e.target.totp.value;
  $$("#limits-table [name]").forEach((i) => { values[i.name] = i.tagName === "SELECT" ? i.value === "true" : Number(i.value.replace(",", ".")); });
  try { const r = await api("/api/limits", { method: "PUT", body: JSON.stringify({ values, totp }) });
    toast(r.loosening.length ? `Zapisano. Poluzowanie od ${dateTime(r.effective_at)}` : "Zapisano limity"); loadRisk(); } catch (err) { toast(err.message); }
});

async function loadBacktest() {
  try { btData = await api("/api/backtest"); } catch (e) { $("#bt-table").innerHTML = `<p class="muted">${esc(e.message)}</p>`; return; }
  renderBacktest();
}
$("#bt-set").onchange = renderBacktest;
function renderBacktest() {
  if (!btData) return;
  const set = btData[$("#bt-set").value];
  const ser = Object.entries(set.equity).map(([name, pts], i) => ({ name: name.replace(" (walk-forward OOS)", ""), slot: i, points: pts.map((p) => [new Date(p[0]).getTime(), p[1]]) }));
  lineChart($("#bt-chart"), ser, { log: true, height: 320, fmt: (v) => (v >= 100 ? nf(0).format(v) : nf(v < 10 ? 2 : 1).format(v)) });
  $("#bt-table").innerHTML = `<table><thead><tr><th>Strategia</th><th class="r">CAGR</th><th class="r">Maks. obsunięcie</th><th class="r">Sharpe</th><th class="r">Sortino</th><th class="r">Profit Factor</th><th class="r">Skuteczność</th><th class="r">Transakcje</th><th class="r">Koszty/rok</th></tr></thead><tbody>${
    set.table.map((m) => `<tr><td>${esc(m.strategy.replace(" (walk-forward OOS)", ""))}</td><td class="r">${pct(m.cagr, 1)}</td><td class="r bad">${pct(m.max_drawdown, 1)}</td><td class="r">${nf().format(m.sharpe)}</td><td class="r">${nf().format(m.sortino)}</td><td class="r">${m.profit_factor == null || !isFinite(m.profit_factor) ? "—" : nf().format(m.profit_factor)}</td><td class="r">${pct(m.win_rate, 0, false)}</td><td class="r">${m.trades}</td><td class="r">${pct(m.cost_drag_per_year, 2, false)}</td></tr>`).join("")
  }</tbody></table><p class="tiny">Okres: ${esc(set.table[0]?.start)} – ${esc(set.table[0]?.end)}. Wyniki historyczne nie gwarantują przyszłych.</p>`;
}

async function loadAudit() {
  const a = await api("/api/audit?limit=300");
  $("#chain-status").className = "pill " + (a.chain_ok ? "good" : "bad");
  $("#chain-status").textContent = a.chain_ok ? "Łańcuch skrótów: nienaruszony" : `Naruszony od wpisu #${a.first_bad_id}`;
  $("#audit-table").innerHTML = `<table><thead><tr><th>#</th><th>Czas</th><th>Kto</th><th>Zdarzenie</th><th>Szczegóły</th></tr></thead><tbody>${
    a.events.map((e) => `<tr><td class="small">${e.id}</td><td class="small">${dateTime(e.ts)}</td><td class="small">${esc(e.actor)}</td><td><b class="small">${esc(e.action)}</b></td><td><pre class="json">${esc(JSON.stringify(e.payload, null, 1)).slice(0, 1500)}</pre></td></tr>`).join("")}</tbody></table>`;
  const JOB_PL = { premarket_briefing: "Raport przed sesją", decision_cycle: "Decyzja handlowa", daily_report: "Raport dzienny",
    weekly_report: "Raport tygodniowy", monthly_report: "Raport miesięczny", monitor: "Monitoring" };
  const jr = await api("/api/jobs").catch(() => []);
  $("#job-runs").innerHTML = jr.length ? `<table><thead><tr><th>Czas</th><th>Zadanie</th><th>Status</th><th>Wynik</th></tr></thead><tbody>${
    jr.map((j) => `<tr><td class="small">${dateTime(j.started_at)}</td><td>${esc(JOB_PL[j.job] || j.job)}</td><td><span class="pill ${j.status === "OK" ? "good" : j.status === "ERROR" ? "bad" : ""}">${esc(j.status)}</span></td><td class="small">${esc(j.detail || "—")}</td></tr>`).join("")}</tbody></table>` : `<p class="muted">Brak uruchomień.</p>`;
  const c = await api("/api/costs");
  $("#llm-costs").innerHTML = c.llm_by_agent.length ? `<table><thead><tr><th>Agent</th><th class="r">Wywołania</th><th class="r">Tokeny wej.</th><th class="r">Tokeny wyj.</th><th class="r">Koszt</th></tr></thead><tbody>${
    c.llm_by_agent.map((x) => `<tr><td>${esc(x.agent)}</td><td class="r">${x.calls}</td><td class="r">${nf(0).format(x.input)}</td><td class="r">${nf(0).format(x.output)}</td><td class="r">${money(x.usd, "USD", 4)}</td></tr>`).join("")}</tbody></table>` : `<p class="muted">Brak wywołań AI.</p>`;
  $("#notifications").innerHTML = c.notifications.length ? `<table><tbody>${c.notifications.map((n) => `<tr><td><span class="pill ${n.priority === "high" ? "bad" : ""}">${esc(n.priority)}</span></td><td><b>${esc(n.title)}</b><div class="small muted">${esc(n.message)}</div></td></tr>`).join("")}</tbody></table>` : `<p class="muted">Brak.</p>`;
}

// ---------------- sterowanie ----------------
$("#kill-btn").onclick = () => { if (!state.status?.kill_switch) $("#kill-dialog").showModal(); else toast("Kill switch już aktywny — zwolnienie w zakładce „Tryb pracy”"); };
$("#kill-confirm").onclick = async () => {
  try { const r = await post("/api/kill-switch", { reason: $("#kill-reason").value }); toast(`Handel zatrzymany. Anulowano ${r.canceled_buy_orders} zleceń kupna.`); } catch (e) { toast(e.message); }
  loadStatus();
};
$("#mode-btn").onclick = async () => {
  const mode = $("#mode-select").value;
  if (mode.startsWith("LIVE") && !confirm("Uwaga: tryb LIVE oznacza transakcje na PIENIĄDZACH RZECZYWISTYCH. Kontynuować?")) return;
  try { await post("/api/mode", { mode, totp: $("#mode-totp").value, confirmation: $("#mode-confirm").value }); toast("Zmieniono tryb"); } catch (e) { toast(e.message); }
  $("#mode-totp").value = ""; loadStatus();
};
$("#mandate-btn").onclick = async () => { try { const r = await post("/api/mandate/approve", { totp: $("#mandate-totp").value }); toast(`Mandat zatwierdzony (${r.sha256.slice(0, 12)}…)`); } catch (e) { toast(e.message); } loadStatus(); };
$("#resume-btn").onclick = async () => { try { await post("/api/resume", { totp: $("#resume-totp").value }); toast("Handel wznowiony"); } catch (e) { toast(e.message); } loadStatus(); };
$("#release-btn").onclick = async () => { try { await post("/api/kill-switch/release", { totp: $("#resume-totp").value }); toast("Kill switch zwolniony"); } catch (e) { toast(e.message); } loadStatus(); };
$("#logout-btn").onclick = async () => { await post("/api/logout"); showLogin(); };

function loadView(v) {
  const m = { overview: () => Promise.all([loadPortfolio(), loadEquity(), loadRecentProposals(), loadRisk()]), positions: loadPortfolio,
    proposals: loadProposals, orders: loadOrders, risk: loadRisk, backtest: loadBacktest, audit: loadAudit, settings: loadStatus };
  return (m[v] || (() => {}))().catch((e) => toast(e.message));
}
function renderCharts() { renderEquity(); renderBacktest(); }
async function refreshAll() { await loadStatus(); await loadView(currentView); }

// ---------------- pierwsze uruchomienie ----------------
function showSetup() { $("#app").classList.add("hidden"); $("#login-view").classList.add("hidden"); $("#setup-view").classList.remove("hidden"); }
$("#setup-totp-btn").onclick = async () => {
  try {
    const r = await post("/api/setup/totp");
    $("#setup-totp-link").href = r.uri; $("#setup-totp-secret").textContent = r.secret;
    $("#setup-totp").classList.remove("hidden"); $("#setup-totp-btn").textContent = "Utwórz nowy klucz 2FA";
  } catch (e) { $("#setup-error").textContent = e.message; }
};
$("#setup-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target); $("#setup-error").textContent = "";
  if (f.get("password") !== f.get("password2")) { $("#setup-error").textContent = "Hasła nie są identyczne."; return; }
  if ($("#setup-totp").classList.contains("hidden")) { $("#setup-error").textContent = "Najpierw utwórz klucz 2FA (krok 1)."; return; }
  try {
    const r = await post("/api/setup/complete", { password: f.get("password"), totp: f.get("totp"),
      alpaca_key: f.get("alpaca_key") || "", alpaca_secret: f.get("alpaca_secret") || "", notifications: f.get("notifications") === "on" });
    e.target.classList.add("hidden"); $("#setup-done").classList.remove("hidden");
    if (r.ntfy_url) { $("#setup-ntfy-topic").textContent = r.ntfy_url.split("/").pop(); $("#setup-ntfy").classList.remove("hidden"); }
  } catch (err) { $("#setup-error").textContent = err.message; }
});
$("#setup-login-btn").onclick = () => { $("#setup-view").classList.add("hidden"); showLogin(); };
$("#ak-btn").onclick = async () => {
  try { await post("/api/settings/alpaca-keys", { alpaca_key: $("#ak-key").value, alpaca_secret: $("#ak-secret").value, totp: $("#ak-totp").value }); toast("Zapisano klucze Alpaca"); }
  catch (e) { toast(e.message); }
  $("#ak-secret").value = ""; $("#ak-totp").value = "";
};

function llmState(l) {
  const el = $("#llm-state"); if (!el || !l) return;
  el.textContent = l.enabled ? `AI włączone · ${l.model} · ${money(l.month_usd, "USD")} z ${money(l.budget_usd, "USD", 0)} w tym miesiącu`
    : l.has_key ? "AI wyłączone — decyzje podejmują reguły ilościowe" : "Brak klucza — decyzje podejmują reguły ilościowe";
}
$("#llm-btn").onclick = async () => {
  try { const r = await post("/api/settings/llm-key", { api_key: $("#llm-key").value, totp: $("#llm-totp").value }); toast(`Zapisano klucz · AI włączone (${r.model})`); await loadStatus(); }
  catch (e) { toast(e.message); }
  $("#llm-key").value = ""; $("#llm-totp").value = "";
};
$("#llm-on").onclick = async () => {
  try { await post("/api/settings/llm-switch", { on: true, totp: $("#llm-totp").value }); toast("AI włączone"); await loadStatus(); } catch (e) { toast(e.message); }
  $("#llm-totp").value = "";
};
$("#llm-off").onclick = async () => {
  try { await post("/api/settings/llm-switch", { on: false }); toast("AI wyłączone"); await loadStatus(); } catch (e) { toast(e.message); }
};
$("#dk-btn").onclick = async () => {
  try { const r = await post("/api/settings/data-keys", { fred_api_key: $("#dk-fred").value, sec_contact: $("#dk-sec").value, totp: $("#dk-totp").value }); toast(`Zapisano: ${r.saved.join(", ")}`); }
  catch (e) { toast(e.message); }
  $("#dk-fred").value = ""; $("#dk-totp").value = "";
};
$("#nt-btn").onclick = async () => {
  try {
    const r = await post("/api/settings/notifications", { totp: $("#nt-totp").value });
    $("#nt-topic").textContent = r.topic; $("#nt-out").classList.remove("hidden");
  } catch (e) { toast(e.message); }
  $("#nt-totp").value = "";
};
$("#nt-copy").onclick = async () => {
  try { await navigator.clipboard.writeText($("#nt-topic").textContent); toast("Skopiowano temat"); }
  catch { toast("Przytrzymaj nazwę tematu, aby ją skopiować"); }
};
$("#nt-test").onclick = async () => {
  try { await post("/api/settings/notifications/test"); toast("Wysłano powiadomienie testowe"); } catch (e) { toast(e.message); }
};

async function boot() {
  initTheme();
  const st = await fetch("/api/setup/status").then((r) => r.json()).catch(() => ({ needed: false }));
  if (st.needed) { showSetup(); return; }
  try {
    await loadStatus(); showApp(); await loadView("overview");
    await loadSymbols();
  } catch { showLogin(); }
  setInterval(() => { if (!document.hidden && !$("#app").classList.contains("hidden")) refreshAll(); }, 60000);
  let rt; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(renderCharts, 200); });
}
boot();

// Zestawienie PIT-38: link do pliku CSV dla wybranego roku (sesja panelu w ciasteczku).
(() => {
  const y = document.getElementById("tax-year"), a = document.getElementById("tax-link");
  if (!y || !a) return;
  const set = () => { a.href = `/api/tax/${encodeURIComponent(y.value)}?fmt=csv`; };
  y.value = new Date().getFullYear();
  y.addEventListener("input", set);
  set();
})();
