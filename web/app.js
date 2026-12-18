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

// Days from today (in India) to the end of the tax year, not from the statement date.
function daysTo(iso) {
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  return Math.max(0, Math.round((Date.parse(iso) - Date.parse(today)) / 864e5));
}
$("#stamp-days").textContent = daysTo("2027-03-31");
$("#stamp").hidden = daysTo("2027-03-31") === 0;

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
  if (!res.ok) throw new Error(body.error || (res.status >= 502 ? "That took too long. Please try again." : `Request failed (${res.status})`));
  return body;
}

// ---------- upload / samples ----------
$("#pdf").addEventListener("change", e => { $("#pdf-name").textContent = e.target.files[0]?.name || "No file chosen"; });

let busy = false;
async function run(task) {          // one request at a time, with the buttons showing it
  if (busy) return;
  busy = true; document.body.classList.add("busy");
  try { await task(); } catch (err) { status(err.message, "error"); }
  finally { busy = false; document.body.classList.remove("busy"); }
}

$("#upload").addEventListener("submit", e => {
  e.preventDefault();
  const file = $("#pdf").files[0];
  if (!file) return status("Choose your CAS PDF first.", "error");
  if (file.size > 10 * 1024 * 1024) return status("That file is over 10 MB. A CAS is usually under 1 MB.", "error");
  run(async () => {
    status("Uploading over an encrypted connection…");
    const up = await api("/upload", { method: "POST", body: "{}" });
    const form = new FormData();
    Object.entries(up.fields).forEach(([k, v]) => form.append(k, v));
    form.append("file", file);
    const s3 = await fetch(up.url, { method: "POST", body: form });
    if (!s3.ok) throw new Error("The upload did not go through. Please try again.");
    status("Reading every transaction. The PDF is deleted as soon as it's read…");
    const out = await api("/analyse", { method: "POST", body: JSON.stringify({ key: up.key, password: $("#password").value }) });
    $("#password").value = "";
    show(out);
  });
});

// Puts the sample PDF and its password in the form, so the real upload can be tried without a statement.
$("#use-demo").addEventListener("click", () => run(async () => {
  status("Getting the sample PDF…");
  const res = await fetch("demo-statement.pdf");
  if (!res.ok) throw new Error("The sample PDF could not be loaded. Please try again.");
  const dt = new DataTransfer();
  dt.items.add(new File([await res.blob()], "demo-statement.pdf", { type: "application/pdf" }));
  $("#pdf").files = dt.files;
  $("#pdf-name").textContent = "demo-statement.pdf";
  $("#password").value = "hisaab2026";
  status("Sample PDF and password filled in. Now press “Do my hisaab”.", "ok");
  $(".go").focus();
}));

document.querySelectorAll("[data-sample]").forEach(b => b.addEventListener("click", () => run(async () => {
  status(`Opening ${b.querySelector("b").textContent.split(",")[0]}'s report…`);
  show(await api("/analyse", { method: "POST", body: JSON.stringify({ sample: b.dataset.sample }) }));
})));

async function loadFromHash() {
  if (current && location.hash === "#r=" + current.id) return;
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
  const sample = /^sample-(.+)$/.exec(out.id);
  $("#nav-who").textContent = sample ? `${sample[1][0].toUpperCase()}${sample[1].slice(1)} (sample)` : "Your hisaab";
  const todo = r.actions.filter(a => a.kind !== "switch_later").length;
  $("#nav-todo").textContent = todo ? `To do (${todo})` : "To do";
  $("#report").hidden = false; $("#report-nav").hidden = false;
  window.history.replaceState(null, "", "#r=" + out.id);
  $("#s-year").scrollIntoView({ behavior: "smooth" });
}

function renderYear(r) {
  const s = r.summary;
  const gainCls = s.gain >= 0 ? "pos" : "neg";
  $("#year-head").innerHTML = s.gain >= 0
    ? `You put in ${rsShort(s.net_invested)}. It's now <span class="good">${rsShort(s.value)}</span>.`
    : `You put in ${rsShort(s.net_invested)}. It's now ${rsShort(s.value)}.`;
  $("#year-strip").innerHTML = `
    <div><div class="lbl">Worth today</div><div class="val">${rs(s.value)}</div></div>
    <div><div class="lbl">Gain</div><div class="val ${gainCls}">${rs(s.gain)}</div></div>
    <div><div class="lbl">Yearly return (XIRR)</div><div class="val ${gainCls}">${pct(s.xirr)}</div></div>
    <div><div class="lbl">In regular plans</div><div class="val">${s.regular_funds} of ${s.funds}</div></div>`;
  const since = dateIN(s.first_investment);
  $("#year-note").textContent = `Statement date ${dateIN(r.as_of)}. Investing since ${since}. ` +
    (underAYear(r) ? "You've been investing for less than a year, so the yearly return will move around a lot." : "");
  renderCalendar(r);
}

function underAYear(r) { return Date.parse(r.as_of) - Date.parse(r.summary.first_investment) < 365 * 864e5; }

// ---------- 2026, month by month, and the card ----------
function renderCalendar(r) {
  const c = r.summary.calendar_year, n = c.sip_months.length;
  const firstMonth = +r.summary.first_investment.slice(0, 4) === c.year ? +r.summary.first_investment.slice(5, 7) : 1;
  const possible = +r.as_of.slice(5, 7) - firstMonth + 1;
  $("#cal-head").innerHTML = c.put_in > 0
    ? `In ${c.year} you added ${rsShort(c.put_in)}` + (n ? (n >= possible ? `, with a SIP in <span class="good">every month</span>${firstMonth > 1 ? " since you started" : ""}.` : `, with a SIP in ${n} of ${possible} months.`) : ".")
      + (c.taken_out > 0 ? ` You took out ${rsShort(c.taken_out)}.` : "")
    : `In ${c.year} you added nothing` + (c.taken_out > 0 ? ` and took out ${rsShort(c.taken_out)}.` : ".");
  $("#months").innerHTML = [..."JFMAMJJASOND"].map((m, i) =>
    `<span class="${c.sip_months.includes(i + 1) ? "on" : ""}" title="${c.sip_months.includes(i + 1) ? "SIP went in" : "No SIP"}">${m}</span>`).join("");
  $("#months").hidden = !n;
  $("#card-save").textContent = `Save my ${c.year} card`;
  document.fonts.ready.then(() => drawCard(r, possible));
}

function drawCard(r, possible) {
  const cv = $("#card"), g = cv.getContext("2d"), W = cv.width, H = cv.height, c = r.summary.calendar_year;
  const font = (w, px) => `${w} ${px}px "Bricolage Grotesque", sans-serif`;
  g.fillStyle = "#C1121F"; g.fillRect(0, 0, W, H);
  g.fillStyle = "rgba(0,0,0,.06)"; for (let x = 0; x < W; x += 9) g.fillRect(x, 0, 3, H);
  g.strokeStyle = "#FFB703"; g.lineWidth = 5; g.strokeRect(36, 36, W - 72, H - 72);
  g.textBaseline = "alphabetic"; g.fillStyle = "#FFB703";
  g.font = '250px "Tiro Devanagari Hindi", serif'; g.fillText("हिसाब", 90, 330);
  g.font = font(800, 96); g.fillText(String(c.year), 96, 470);

  const lines = [];
  const b = r.benchmark;
  if (underAYear(r)) lines.push(["Year one", "started investing this year"]);
  else if (r.summary.xirr != null) lines.push([pct(r.summary.xirr), `a year since ${r.summary.first_investment.slice(0, 4)}`]);
  if (b && b.actual_xirr != null && b.index_xirr != null && !underAYear(r))
    lines.push(b.difference >= 0 ? ["Ahead", `of a Nifty 50 index fund (${pct(b.index_xirr)})`] : ["Behind", `a Nifty 50 index fund (${pct(b.index_xirr)})`]);
  if (c.sip_months.length) lines.push([`${c.sip_months.length}/${possible}`, "months with a SIP"]);
  lines.push([`${r.summary.funds - r.summary.regular_funds}/${r.summary.funds}`, "funds in direct plans"]);
  lines.slice(0, 4).forEach(([big, small], i) => {
    const y = 590 + i * 160;
    g.fillStyle = "rgba(255,183,3,.45)"; g.fillRect(96, y - 86, W - 192, 2);
    g.fillStyle = "#FFF6E0"; g.font = font(800, 84); g.fillText(big, 96, y);
    g.font = font(600, 44); g.fillStyle = "#FFD166"; g.fillText(small, 96, y + 54, W - 192);
  });
  g.fillStyle = "#FFF6E0"; g.font = font(600, 36);
  g.fillText("Your funds' year, and what to do before 31 March", 96, H - 120);
  g.font = font(400, 30); g.fillStyle = "#FFD166"; g.fillText(/^(localhost|127\.)/.test(location.hostname) ? "dsokpge2wcdii.cloudfront.net" : location.host, 96, H - 74);
}

$("#card-save").addEventListener("click", () => $("#card").toBlob(async blob => {
  const file = new File([blob], "hisaab-2026.png", { type: "image/png" });
  if (matchMedia("(pointer: coarse)").matches && navigator.canShare?.({ files: [file] })) {
    try { await navigator.share({ files: [file] }); return; } catch (e) { if (e.name === "AbortError") return; }
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = file.name; a.click();
}));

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
  el.innerHTML = hbars(rows.map(d => ({ ...d, sub: d.xirr != null ? pct(d.xirr) + " a year" : "" })));
  $("#bench-note").textContent = `Same rupees, same dates since ${dateIN(b.since)}, into ${b.index}. These are past returns, not a forecast.`;
}

function renderLeak(r) {
  const L = r.leak, el = $("#leak-chart");
  if (!L.items.length) {
    $("#leak-head").innerHTML = `<span class="good">All your money is in direct plans.</span> No commission is coming out of your returns.`;
    el.innerHTML = ""; $("#leak-note").textContent = "Regular plans pay a distributor every year out of your returns. You don't have any."; return;
  }
  $("#leak-head").innerHTML = `Regular plans cost you about <em>${rs(L.annual)}</em> a year. Over ten years that grows to <em>${rsShort(L.ten_year)}</em>.`;
  el.innerHTML = hbars(L.items.map(i => ({ label: shortName(i.name), value: i.ten_year, color: "#C1121F",
    sub: `${i.gap_pp.toFixed(2)}% a year${i.estimated ? " (estimated)" : ""} · ${rs(i.annual)}` })));
  $("#leak-note").textContent = `Each regular plan holds the same shares as its direct twin but charges more every year to pay a distributor. ` +
    `The gap is measured from AMFI NAVs for each fund. The bars show ten years of it. The 10-year figure assumes ${(L.assumed_return * 100).toFixed(0)}% a year before costs${r.holdings.some(h => h.type !== "EQUITY") ? " (7% for debt funds)" : ""}.`;
}

function renderTax(r) {
  const t = r.tax, used = Math.min(t.realised_ltcg, t.exemption), left = t.headroom, el = $("#tax-meter");
  const days = daysTo(r.tax_year.end);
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
  redirect_sip: "Today · no tax", switch: "Before 31 March", switch_debt: "Weigh it up first",
  harvest: "Before 31 March", loss: "Before 31 March", switch_later: "Later",
};
function actionText(a, acts = []) {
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
        a.saves_10y, "less in fees over 10 years"];
    case "switch_debt":
      return [`Consider moving ${f} to the direct plan`,
        (a.slab_gain > 0
          ? `It's a debt fund, so ${rs(a.slab_gain)} of its gain is taxed at your income slab${a.tax_now > 0 ? `, plus about ${rs(a.tax_now)} on the older units` : ""}.`
          : `Its units were bought before April 2023, so the ${rs(a.gain_used)} gain is taxed at a flat 12.5%: about ${rs(a.tax_now)} if you move it all now.`) +
        " The tax-free limit doesn't cover debt funds. Compare that tax with the fee you'd save.",
        a.saves_10y, "less in fees over 10 years"];
    case "harvest":
      return [`Book ${rs(a.gain_used)} of gain in ${f}, tax-free`,
        `Sell ${inr.format(Math.round(a.units))} units, then put the same money back in. You hold the same fund at a higher cost price, so you pay less tax later. The new units start a fresh 12-month count.`,
        a.future_tax_saved, "less tax later"];
    case "loss":
      return [`Book the loss in ${f}`,
        `Selling it sets ${rs(-a.gain_used)} of loss against gains you've already booked this year.`,
        a.tax_saved_now, "tax saved now"];
    case "switch_later": {
      const started = acts.some(b => b.kind === "switch" && b.fund === a.fund);
      const april = a.when && a.when.endsWith("04-01");
      return [`Move ${started ? "the rest of " : ""}${f}${a.when ? ` from ${dateIN(a.when)}` : " later"}`,
        `${inr.format(Math.round(a.units))} units, worth ${rs(a.amount)}. ` +
        (april ? "A new tax-free limit starts on 1 April, shared by all your funds. " : a.relocks ? "That's when the lock-in on the first of them ends. " : "By then the units count as long-term. ") +
        (a.tax_if_all_at_once > 0
          ? `This fund holds ${rs(a.gain_left)} of taxable gain. Moving it all in one tax year would cost up to ${rs(a.tax_if_all_at_once)} in tax, so move it in yearly slices that fit the limit.`
          : `Its ${rs(a.gain_left)} of gain fits inside one year's limit.`) +
        (a.relocks && april ? " ELSS units can only move once their own three-year lock-in ends." : ""),
        a.saves_10y, "less in fees over 10 years"];
    }
  }
  return [f, "", 0, ""];
}

function renderActions(r) {
  const list = $("#act-list"), acts = r.actions;
  const now = acts.filter(a => a.kind !== "switch_later");
  const total = now.reduce((s, a) => s + (a.score || 0), 0);
  $("#act-head").innerHTML = acts.length
    ? (now.length ? (now.every(a => a.kind === "switch_debt") ? `${now.length} move${now.length > 1 ? "s" : ""} to weigh up now. The bigger ones start on 1 April.`
        : `${now.length} thing${now.length > 1 ? "s" : ""} to do${now.length > 1 ? ". Together" : ","} worth about <em>${rsShort(total)}</em> over ten years.`) : "Nothing to do before 31 March. Here's what comes later.")
    : "Nothing to fix. You're on direct plans and there's no gain to book yet.";
  $("#act-order").textContent = acts.some(a => a.kind === "redirect_sip")
    ? "SIP changes come first because they cost nothing. After that, the biggest saving comes first." : "";
  const done = JSON.parse(localStorage.getItem("hisaab-done-" + current.id) || "[]");
  list.innerHTML = acts.map((a, i) => {
    const [h, p, val, unit] = actionText(a, acts);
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
    <td data-l="Value">${rs(h.value)}</td><td data-l="Gain">${rs(h.gain)}</td><td data-l="Yearly return">${pct(h.xirr)}</td>
    <td data-l="Taxable long-term gain">${rs(h.type === "EQUITY" ? h.lt_gain : h.debt_lt_gain)}</td><td data-l="SIP a month">${h.sip_monthly ? rs(h.sip_monthly) : "—"}</td>
    <td data-l="Extra fee a year">${h.gap_pp != null ? h.gap_pp.toFixed(2) + "%" : "—"}</td></tr>`).join("");
  $("#holdings").innerHTML = `<thead><tr><th>Fund</th><th>Value</th><th>Gain</th><th>Yearly return</th><th>Taxable LT gain</th><th>SIP / month</th><th>Extra fee / yr</th></tr></thead><tbody>${rows}</tbody>`;
  $("#warnings").innerHTML = r.warnings.map(w => `<li>${esc(w)}</li>`).join("");
}

// ---------- horizontal bars (plain HTML, so labels stay readable on a phone) ----------
function hbars(rows) {
  const max = Math.max(...rows.map(r => r.value), 1);
  return rows.map(r => `<div class="bar-row">
    <div class="bar-label">${esc(r.label)}${r.sub ? `<small>${esc(r.sub)}</small>` : ""}</div>
    <div class="bar-track"><i style="width:${Math.max((r.value / max) * 100, 1).toFixed(1)}%;background:${r.color}"></i><b>${esc(rsShort(r.value))}</b></div>
  </div>`).join("");
}

// ---------- calendar reminder & share ----------
function icsText(t) { return t.replace(/\\/g, "\\\\").replace(/[,;]/g, "\\$&").replace(/\n/g, "\\n"); }
$("#ics").addEventListener("click", () => {
  const acts = current?.report.actions.filter(a => a.kind !== "switch_later") || [];
  const steps = acts.map((a, i) => `${i + 1}. ${actionText(a)[0]}`).join("\n");
  const link = location.origin + location.pathname + "#r=" + current.id;
  const ics = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hisaab//EN", "BEGIN:VEVENT",
    `UID:hisaab-${current.id}@hisaab`, "DTSTAMP:" + new Date().toISOString().replace(/[-:]/g, "").slice(0, 15) + "Z",
    "DTSTART;VALUE=DATE:20270315", "DTEND;VALUE=DATE:20270316", "SUMMARY:Hisaab: finish before 31 March",
    `DESCRIPTION:${icsText(steps) || "Review your funds"}\\n\\nYour report: ${link}`,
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

$("#print").addEventListener("click", () => window.print());

// ---------- ask ----------
function renderChips(r) {
  const reg = r.holdings.find(h => h.plan === "regular");
  const qs = ["Explain my report in simple words",
    reg ? `What if I switch ${shortName(reg.name)} today?` : "What is XIRR?",
    reg ? "Mera regular plan ka kharcha kitna hai?" : "Mujhe abhi kya karna chahiye?", "मेरे पास टैक्स-फ्री कितना बचा है?", "Which stock should I buy?"];
  $("#chips").innerHTML = qs.map(q => `<button type="button">${esc(q)}</button>`).join("");
  $("#chips").querySelectorAll("button").forEach(b => b.addEventListener("click", () => askQ(b.textContent)));
}
$("#ask").addEventListener("submit", e => { e.preventDefault(); const q = $("#q").value.trim(); if (q) askQ(q); });

const TOOL_LABEL = { portfolio_overview: "overview", list_holdings: "holdings", recommended_actions: "action list",
  switch_fund_cost: "switch cost", redirect_sip_saving: "SIP saving", explain_term: "glossary" };

async function askQ(q) {
  if (!current || $("#ask").classList.contains("busy")) return;
  $("#ask").classList.add("busy");
  $("#q").value = "";
  const chat = $("#chat");
  chat.insertAdjacentHTML("beforeend", `<div class="msg user">${esc(q)}</div>`);
  const wait = document.createElement("div");
  wait.className = "msg bot thinking"; wait.textContent = "Working it out from your numbers…";
  chat.append(wait);
  wait.scrollIntoView({ block: "nearest", behavior: "smooth" });
  try {
    const out = await api("/ask", { method: "POST", body: JSON.stringify({ id: current.id, question: q, history: turns }) });
    turns.push({ role: "user", text: q }, { role: "assistant", text: out.answer });
    const steps = out.tools.length ? "Used: " + out.tools.map(t => TOOL_LABEL[t.tool] + (t.args.fund ? ` (${t.args.fund})` : "")).join(" → ") : "";
    wait.className = "msg bot";
    const n = out.checked?.withheld ? 0 : out.checked?.amounts || 0;
    const badge = n ? `<div class="checked-ok">✓ ${n} rupee amount${n > 1 ? "s" : ""} checked against your report</div>` : "";
    wait.innerHTML = `${esc(out.answer)}${badge}<div class="steps">${out.guardrail ? "Refused by a fixed rule, before any AI model was called · " : ""}${esc(steps)}${steps ? " · " : ""}${out.latency_s}s</div>`;
  } catch (err) { wait.className = "msg bot"; wait.textContent = err.message; }
  finally { $("#ask").classList.remove("busy"); wait.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
}

loadFromHash();
