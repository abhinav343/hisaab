"use strict";
// Hisaab front end: upload -> analyse -> render the report -> ask questions about it.

const $ = (s, el = document) => el.querySelector(s);
const API = "/api";
let current = null;          // { id, report }
let turns = [];              // chat turns for the assistant

// ---------- formatting ----------
const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
function rs(x) { return x == null ? "—" : (x < 0 ? "−" : "") + "₹" + inr.format(Math.abs(Math.round(x))); }
function rsShort(x) {
  if (x == null) return "—";
  const a = Math.abs(x), s = x < 0 ? "−" : "";
  if (a >= 1e7) return `${s}₹${(a / 1e7).toFixed(2)} crore`;
  if (a >= 1e5) return `${s}₹${(a / 1e5).toFixed(2)} lakh`;
  return s + "₹" + inr.format(Math.round(a));
}
function pct(x, d = 1) { return x == null ? "—" : (x * 100).toFixed(d) + "%"; }
function dateIN(iso) {
  if (!iso) return "";
  return new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}
function shortName(n) {
  return n.replace(/\s*\(erstwhile[^)]*\)/i, "").replace(/\s*-\s*(Regular|Direct) Plan.*$/i, "")
          .replace(/\s*-\s*Growth.*$/i, "").trim();
}
function esc(s) { return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

// ---------- status ----------
function status(msg, kind = "") {
  const el = $("#status");
  if (!msg) { el.hidden = true; return; }
  el.textContent = msg; el.className = "status " + kind; el.hidden = false;
}

async function api(path, opts = {}) {
  const res = await fetch(API + path, { headers: { "content-type": "application/json" }, ...opts });
  let body = {};
  try { body = await res.json(); } catch (_) { /* empty */ }
  if (!res.ok) throw new Error(body.error || `Request failed (${res.status})`);
  return body;
}

// ---------- upload / samples ----------
$("#pdf").addEventListener("change", e => { $("#pdf-name").textContent = e.target.files[0]?.name || "No file chosen"; });

$("#upload").addEventListener("submit", async e => {
  e.preventDefault();
  const file = $("#pdf").files[0];
  if (!file) return status("Choose your CAS PDF first.", "error");
  if (file.size > 10 * 1024 * 1024) return status("That file is over 10 MB. A CAS is usually under 1 MB.", "error");
  try {
    status("Uploading over an encrypted connection…");
    const up = await api("/upload", { method: "POST", body: "{}" });
    const form = new FormData();
    Object.entries(up.fields).forEach(([k, v]) => form.append(k, v));
    form.append("file", file);
    const s3 = await fetch(up.url, { method: "POST", body: form });
    if (!s3.ok) throw new Error("The upload did not go through. Please try again.");
    status("Reading your statement. The PDF is deleted as soon as it's read…");
    const out = await api("/analyse", { method: "POST", body: JSON.stringify({ key: up.key, password: $("#password").value }) });
    $("#password").value = "";
    show(out);
  } catch (err) { status(err.message, "error"); }
});

document.querySelectorAll("[data-sample]").forEach(b => b.addEventListener("click", async () => {
  try {
    status(`Opening ${b.querySelector("b").textContent}'s statement…`);
    show(await api("/analyse", { method: "POST", body: JSON.stringify({ sample: b.dataset.sample }) }));
  } catch (err) { status(err.message, "error"); }
}));

async function loadFromHash() {
  const m = location.hash.match(/^#r=([A-Za-z0-9_-]{6,40})$/);
  if (!m) return;
  try { status("Opening the saved report…"); show(await api("/report/" + m[1])); }
  catch (err) { status(err.message, "error"); }
}
window.addEventListener("hashchange", loadFromHash);

// ---------- render ----------
function show(out) {
  current = out; turns = [];
  $("#chat").innerHTML = "";
  status("");
  const r = out.report;
  renderYear(r); renderBench(r); renderLeak(r); renderTax(r); renderActions(r); renderChips(r); renderHoldings(r);
  $("#report").hidden = false;
  window.history.replaceState(null, "", "#r=" + out.id);
  $("#s-year").scrollIntoView({ behavior: "smooth" });
}

function renderYear(r) {
  const s = r.summary;
  const gainCls = s.gain >= 0 ? "pos" : "neg";
  $("#year-head").innerHTML = s.gain >= 0
    ? `You put in ${rsShort(s.net_invested)}. It's now <em>${rsShort(s.value)}</em>.`
    : `You put in ${rsShort(s.net_invested)}. It's now ${rsShort(s.value)}.`;
  $("#year-strip").innerHTML = `
    <div><div class="lbl">Worth today</div><div class="val">${rs(s.value)}</div></div>
    <div><div class="lbl">Gain</div><div class="val ${gainCls}">${rs(s.gain)}</div></div>
    <div><div class="lbl">Yearly return (XIRR)</div><div class="val ${gainCls}">${pct(s.xirr)}</div></div>
    <div><div class="lbl">Funds · regular plans</div><div class="val">${s.funds} · ${s.regular_funds}</div></div>`;
  const since = dateIN(s.first_investment);
  $("#year-note").textContent = `Statement date ${dateIN(r.as_of)}. Investing since ${since}. ` +
    (s.sip_months_this_year ? `SIP instalments went in during ${s.sip_months_this_year} of the last 12 months.` : "");
}

function renderBench(r) {
  const b = r.benchmark, el = $("#bench-chart");
  if (!b) { $("#bench-head").textContent = "No equity funds to compare."; el.innerHTML = ""; $("#bench-note").textContent = ""; return; }
  const ahead = b.difference >= 0;
  $("#bench-head").innerHTML = ahead
    ? `Your equity funds beat a plain Nifty 50 index fund by <span class="good">${rsShort(b.difference)}</span>.`
    : `A plain Nifty 50 index fund would have left you <em>${rsShort(-b.difference)}</em> richer.`;
  const rows = [
    { label: "Your equity funds", value: b.actual_value, xirr: b.actual_xirr, color: "#C1121F" },
    { label: "Same money in a Nifty 50 index fund", value: b.index_value, xirr: b.index_xirr, color: "#8A847A" },
    { label: "Money you put in", value: b.invested, xirr: null, color: "#D9CBA8" },
  ];
  el.innerHTML = hbars(rows, v => rsShort(v), (d) => `${d.label}: ${rs(d.value)}${d.xirr != null ? " · " + pct(d.xirr) + " a year" : ""}`);
  bindTips(el);
  $("#bench-note").textContent = `Same rupees, same dates since ${dateIN(b.since)}, into ${b.index}. ` +
    `Yearly return: yours ${pct(b.actual_xirr)}, the index fund ${pct(b.index_xirr)}. Past returns, not a forecast.`;
}

function renderLeak(r) {
  const L = r.leak, el = $("#leak-chart");
  if (!L.items.length) {
    $("#leak-head").innerHTML = `<span class="good">All your money is in direct plans.</span> No commission is coming out of your returns.`;
    el.innerHTML = ""; $("#leak-note").textContent = "Regular plans pay a distributor every year out of your returns. You don't have any."; return;
  }
  $("#leak-head").innerHTML = `Regular plans cost you <em>${rs(L.annual)}</em> this year. Over ten years that grows to <em>${rsShort(L.ten_year)}</em>.`;
  const rows = L.items.map(i => ({ label: shortName(i.name), value: i.ten_year, color: "#C1121F",
    tip: `${shortName(i.name)}: ${i.gap_pp.toFixed(2)} points a year more than its direct plan${i.estimated ? " (estimated)" : ""}. ${rs(i.annual)} this year, ${rs(i.ten_year)} over 10 years.` }));
  el.innerHTML = hbars(rows, v => rsShort(v), d => d.tip);
  bindTips(el);
  $("#leak-note").textContent = `Each regular plan holds the same shares as its direct twin but charges more every year to pay a distributor. ` +
    `The gap is measured from AMFI NAVs for each fund. The 10-year figure assumes ${(L.assumed_return * 100).toFixed(0)}% a year before costs.`;
}

function renderTax(r) {
  const t = r.tax, used = Math.min(t.realised_ltcg, t.exemption), left = t.headroom, el = $("#tax-meter");
  const days = r.tax_year.days_left;
  $("#tax-head").innerHTML = left > 0
    ? `${rs(left)} of gains can still be booked <span class="good">tax-free</span> before 31 March. ${days} days left.`
    : `You've used this year's ${rs(t.exemption)} tax-free limit. ${t.tax_due_so_far > 0 ? `Tax on gains so far: <em>${rs(t.tax_due_so_far)}</em>.` : ""}`;
  const uw = (used / t.exemption) * 100, lw = (left / t.exemption) * 100;
  el.innerHTML = `
    <div class="track" role="img" aria-label="${rs(used)} used, ${rs(left)} left of ${rs(t.exemption)}">
      ${uw > 0 ? `<div class="used" style="width:${uw}%" title="Already booked: ${rs(used)}"></div>` : ""}
      ${lw > 0 ? `<div class="left" style="width:${lw}%" title="Still tax-free: ${rs(left)}"></div>` : ""}
    </div>
    <div class="legend"><span><i style="background:#8A847A"></i>Booked this tax year ${rs(t.realised_ltcg)}</span>
      <span><i style="background:#0A6B42"></i>Still tax-free ${rs(left)}</span><span>Limit ${rs(t.exemption)}</span></div>`;
  $("#tax-note").textContent = `Long-term gains on equity funds (units held over 12 months) are tax-free up to ${rs(t.exemption)} each tax year. ` +
    `Unused limit does not carry over. Your funds hold ${rs(t.harvestable_gain)} of long-term gain you could book.`;
}

const KIND = {
  redirect_sip: "Today · no tax", switch: "Before 31 March", switch_debt: "Check your slab first",
  harvest: "Before 31 March", loss: "Before 31 March", switch_later: "Later",
};
function actionText(a) {
  const f = shortName(a.fund), tgt = a.target ? shortName(a.target) : "its direct plan";
  switch (a.kind) {
    case "redirect_sip":
      return [`Send your ${rs(a.monthly)} monthly SIP in ${f} to the direct plan`,
        `Start the same SIP in ${tgt} (direct) and stop the regular one. Nothing is sold, so there is no tax.` +
        (a.relocks ? " New ELSS instalments lock for three years, as they do now." : ""),
        a.saves_10y, "more after 10 years"];
    case "switch":
      return [`Move ${inr.format(Math.round(a.units))} units of ${f} to the direct plan`,
        `That's about ${rs(a.amount)} and books ${rs(a.gain_used)} of long-term gain, inside your tax-free limit, so the tax is ₹0.` +
        (a.relocks ? " The new ELSS units start a fresh three-year lock-in." : "") +
        (a.tax_if_all_now > 0 ? ` Moving all of it today would cost ${rs(a.tax_if_all_now)} in tax.` : ""),
        a.saves_10y, "saved over 10 years"];
    case "switch_debt":
      return [`Consider moving ${f} to the direct plan`,
        `It's a debt fund, so the ${rs(a.gain_used)} gain is taxed at your income slab. Worth it if your slab is low or the gain is small.`,
        a.saves_10y, "saved over 10 years"];
    case "harvest":
      return [`Book ${rs(a.gain_used)} of gain in ${f}, tax-free`,
        `Sell ${inr.format(Math.round(a.units))} units and buy them back the same day. Your holding stays the same, but the cost price resets higher, so future tax is lower.`,
        a.future_tax_saved, "less tax later"];
    case "loss":
      return [`Book the loss in ${f}`,
        `Selling it sets ${rs(-a.gain_used)} of loss against gains you've already booked this year.`,
        a.tax_saved_now, "tax saved now"];
    case "switch_later":
      return [`Move the rest of ${f} on or after ${dateIN(a.when)}`,
        `${inr.format(Math.round(a.units))} units (${rs(a.amount)}). ${a.when && a.when.endsWith("04-01") ? "A new tax-free limit starts on 1 April." : "By then the units count as long-term."}` +
        (a.relocks ? " ELSS units can only move once their three-year lock-in ends." : ""),
        a.saves_10y, "saved over 10 years"];
  }
  return [f, "", 0, ""];
}

function renderActions(r) {
  const list = $("#act-list"), acts = r.actions;
  const now = acts.filter(a => a.kind !== "switch_later");
  const total = now.reduce((s, a) => s + (a.score || 0), 0);
  $("#act-head").innerHTML = acts.length
    ? (now.length ? `${now.length} thing${now.length > 1 ? "s" : ""} to do. Together worth about <em>${rsShort(total)}</em>.` : "Nothing to do before 31 March. Here's what comes later.")
    : "Nothing to fix. You're on direct plans and there's no gain to book yet.";
  const done = JSON.parse(localStorage.getItem("hisaab-done-" + current.id) || "[]");
  list.innerHTML = acts.map((a, i) => {
    const [h, p, val, unit] = actionText(a);
    const checked = done.includes(i);
    return `<li class="act ${a.kind === "switch_later" ? "later" : ""} ${checked ? "checked" : ""}" data-i="${i}">
      <div><span class="tag">${KIND[a.kind] || ""}</span><h3>${esc(h)}</h3><p>${esc(p)}</p>
        <label class="done"><input type="checkbox" ${checked ? "checked" : ""}> I'll do this</label></div>
      <div class="saves">${val ? `<b>${rsShort(val)}</b><span>${unit}</span>` : ""}</div></li>`;
  }).join("") || `<li class="empty">${firstLongTerm(r)}</li>`;
  list.querySelectorAll("input[type=checkbox]").forEach(cb => cb.addEventListener("change", e => {
    const li = e.target.closest(".act"), i = +li.dataset.i;
    const s = new Set(JSON.parse(localStorage.getItem("hisaab-done-" + current.id) || "[]"));
    e.target.checked ? s.add(i) : s.delete(i);
    localStorage.setItem("hisaab-done-" + current.id, JSON.stringify([...s]));
    li.classList.toggle("checked", e.target.checked);
  }));
}

function firstLongTerm(r) {
  const d = r.holdings.map(h => h.st_turns_lt_on).filter(Boolean).sort()[0];
  return d ? `Keep going. Your first SIP units turn long-term on <b>${dateIN(d)}</b>. After that, up to ₹1,25,000 of gain a year can be booked tax-free.`
           : "Keep going. Nothing needs changing right now.";
}

function renderHoldings(r) {
  const rows = r.holdings.map(h => `<tr>
    <td>${esc(shortName(h.name))} <span class="pill ${h.plan}">${h.plan}</span>${h.elss ? ' <span class="pill direct" style="background:#3D3833">ELSS</span>' : ""}</td>
    <td>${rs(h.value)}</td><td>${rs(h.gain)}</td><td>${pct(h.xirr)}</td>
    <td>${rs(h.lt_gain)}</td><td>${h.sip_monthly ? rs(h.sip_monthly) : "—"}</td>
    <td>${h.gap_pp != null ? h.gap_pp.toFixed(2) + " pts" : "—"}</td></tr>`).join("");
  $("#holdings").innerHTML = `<thead><tr><th>Fund</th><th>Value</th><th>Gain</th><th>XIRR</th><th>Long-term gain</th><th>SIP / month</th><th>Extra cost / yr</th></tr></thead><tbody>${rows}</tbody>`;
  $("#warnings").innerHTML = r.warnings.map(w => `<li>${esc(w)}</li>`).join("");
}

// ---------- horizontal bars (one measure, direct-labelled, hover tooltips) ----------
function hbars(rows, fmt, tipFn) {
  const W = 900, rowH = 46, labelW = 300, pad = 120, H = rows.length * rowH + 10;
  const max = Math.max(...rows.map(r => r.value), 1);
  const scale = v => (v / max) * (W - labelW - pad);
  const bars = rows.map((r, i) => {
    const y = i * rowH + 8, w = Math.max(scale(r.value), 4);
    return `<g data-tip="${esc(tipFn(r))}">
      <rect class="bar-hit" x="0" y="${y - 6}" width="${W}" height="${rowH}"></rect>
      <text x="0" y="${y + 20}" font-size="14">${esc(r.label.length > 38 ? r.label.slice(0, 36) + "…" : r.label)}</text>
      <rect x="${labelW}" y="${y + 4}" width="${w}" height="24" rx="4" fill="${r.color}"></rect>
      <text x="${labelW + w + 10}" y="${y + 21}" font-size="15" font-weight="600">${esc(fmt(r.value))}</text></g>`;
  }).join("");
  return `<svg viewBox="0 0 ${W} ${H}" role="img">${bars}
    <line class="axis" x1="${labelW}" x2="${labelW}" y1="0" y2="${H}"></line></svg>`;
}
function bindTips(root) {
  let tip = $(".tip");
  if (!tip) { tip = document.createElement("div"); tip.className = "tip"; tip.hidden = true; document.body.append(tip); }
  root.querySelectorAll("[data-tip]").forEach(g => {
    g.addEventListener("mousemove", e => { tip.textContent = g.dataset.tip; tip.hidden = false;
      tip.style.left = Math.min(e.clientX + 14, innerWidth - 300) + "px"; tip.style.top = e.clientY + 14 + "px"; });
    g.addEventListener("mouseleave", () => { tip.hidden = true; });
  });
}

// ---------- calendar reminder & share ----------
$("#ics").addEventListener("click", () => {
  const acts = current?.report.actions.filter(a => a.kind !== "switch_later") || [];
  const lines = acts.map((a, i) => `${i + 1}. ${actionText(a)[0]}`).join("\\n");
  const link = location.origin + location.pathname + "#r=" + current.id;
  const ics = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hisaab//EN", "BEGIN:VEVENT",
    `UID:hisaab-${current.id}@hisaab`, "DTSTAMP:" + new Date().toISOString().replace(/[-:]/g, "").slice(0, 15) + "Z",
    "DTSTART;VALUE=DATE:20270315", "DTEND;VALUE=DATE:20270316", "SUMMARY:Hisaab: finish before 31 March",
    `DESCRIPTION:${lines || "Review your funds"}\\n\\nYour report: ${link}`,
    "BEGIN:VALARM", "TRIGGER:-PT0M", "ACTION:DISPLAY", "DESCRIPTION:Hisaab reminder", "END:VALARM",
    "END:VEVENT", "END:VCALENDAR"].join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([ics], { type: "text/calendar" }));
  a.download = "hisaab-31-march.ics"; a.click();
});
$("#share").addEventListener("click", async () => {
  const link = location.origin + location.pathname + "#r=" + current.id;
  try { await navigator.clipboard.writeText(link); $("#share").textContent = "Link copied. It works for 30 days."; }
  catch (_) { prompt("Copy this link:", link); }
});

// ---------- ask ----------
function renderChips(r) {
  const reg = r.holdings.find(h => h.plan === "regular");
  const qs = ["Explain my report in simple words",
    reg ? `What if I switch ${shortName(reg.name)} today?` : "What is XIRR?",
    "मेरे पास टैक्स-फ्री कितना बचा है?", "Which stock should I buy?"];
  $("#chips").innerHTML = qs.map(q => `<button type="button">${esc(q)}</button>`).join("");
  $("#chips").querySelectorAll("button").forEach(b => b.addEventListener("click", () => askQ(b.textContent)));
}
$("#ask").addEventListener("submit", e => { e.preventDefault(); const q = $("#q").value.trim(); if (q) askQ(q); });

const TOOL_LABEL = { portfolio_overview: "overview", list_holdings: "holdings", recommended_actions: "action list",
  switch_fund_cost: "switch cost", redirect_sip_saving: "SIP saving", explain_term: "glossary" };

async function askQ(q) {
  if (!current) return;
  $("#q").value = "";
  const chat = $("#chat");
  chat.insertAdjacentHTML("beforeend", `<div class="msg user">${esc(q)}</div>`);
  const wait = document.createElement("div");
  wait.className = "msg bot thinking"; wait.textContent = "Working it out from your numbers…";
  chat.append(wait);
  try {
    const out = await api("/ask", { method: "POST", body: JSON.stringify({ id: current.id, question: q, history: turns }) });
    turns.push({ role: "user", text: q }, { role: "assistant", text: out.answer });
    const steps = out.tools.length ? "Used: " + out.tools.map(t => TOOL_LABEL[t.tool] + (t.args.fund ? ` (${t.args.fund})` : "")).join(" → ") : "";
    wait.className = "msg bot";
    wait.innerHTML = `${esc(out.answer)}<div class="steps">${out.guardrail ? "Blocked by the safety guardrail · " : ""}${esc(steps)}${steps ? " · " : ""}${out.latency_s}s</div>`;
  } catch (err) { wait.className = "msg bot"; wait.textContent = err.message; }
}

loadFromHash();
