// Grad Assistantships USA: the list page. Plain JavaScript, no build step. Needs common.js.
// The GitHub repository that holds this site (used for the Submit / Report links).
const REPO = "Nishani53/grad-assistantships-usa";

const PAGE_SIZE = 30;
const { saved, toast, calendar, daysUntil, todayISO, DAY } = window.GAU;
const $ = (id) => document.getElementById(id);
const state = { all: [], shown: [], limit: PAGE_SIZE, styles: {}, icons: {}, map: null, firstDraw: true };
const FILTERS = ["q", "field", "degree", "country", "state", "intl", "funding", "sort", "newonly", "view"];
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const SVGNS = "http://www.w3.org/2000/svg";

const weekAgo = () => new Date(Date.now() - 7 * DAY).toISOString().slice(0, 10);
const plural = (n, word, many) => `${n.toLocaleString()} ${n === 1 ? word : many || word + "s"}`;

function safeUrl(u) {
  try { const x = new URL(u); return ["http:", "https:"].includes(x.protocol) ? x.href : null; }
  catch { return null; }
}
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = String(text);
  return n;
}
function svgEl(tag, attrs) {
  const n = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
  return n;
}
function shortDate(iso, withYear) {
  const d = new Date(iso + "T12:00:00");
  return d.toLocaleDateString("en-US", withYear ? { month: "short", day: "numeric", year: "numeric" } : { month: "short", day: "numeric" });
}
function issueUrl(template, fields) {
  return `https://github.com/${REPO}/issues/new?${new URLSearchParams({ template, ...fields })}`;
}
const styleOf = (field) => state.styles[field] || state.styles["Other related field"] || { color: "#647468", icon: "spark" };
function fieldIcon(field, size = 24) {
  const s = svgEl("svg", { viewBox: "0 0 24 24", width: size, height: size, fill: "none", stroke: "currentColor",
    "stroke-width": "1.8", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" });
  s.append(svgEl("path", { d: state.icons[styleOf(field).icon] || "" }));
  return s;
}
const icon = (d, extra = "") => {
  const s = svgEl("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" });
  s.innerHTML = `<path d="${d}"${extra}/>`;
  return s;
};
const HEART = "M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z";

/* ---------- plain-language wording (same as pipeline/present.py) ---------- */
function fundingMessage(x) {
  const stipend = x.stipend || "", text = x.funding || "", status = x.funding_status || "Not stated";
  const tuition = { Covered: "Tuition covered", "Partly covered": "Tuition partly covered" }[x.tuition] || "";
  if (stipend) return { head: `Stipend: ${stipend}${tuition ? " · " + tuition : ""}`, more: text && text.toLowerCase() !== stipend.toLowerCase() ? text : "", missing: false };
  if (text) return { head: text, more: tuition, missing: false };
  if (status === "Funded" || status === "Partially funded") {
    return { head: (status === "Funded" ? "Funded" : "Partly funded") + (tuition ? " · " + tuition : ""),
      more: "The posting doesn't give the amount. Email the advisor to ask.", missing: true };
  }
  return { head: "Funding not mentioned", more: "The posting doesn't mention funding. Email the advisor before you apply.", missing: true };
}
function eligibilityMessage(x) {
  const v = x.international || "Not stated";
  if (v === "Open to international applicants") return { head: "International students can apply", more: "", missing: false };
  if (v === "US citizens / permanent residents only") {
    return { head: (x.country === "Canada" ? "Canadian citizens and permanent residents" : "US citizens and permanent residents") + " only", more: "", missing: false };
  }
  return { head: "Not stated", more: "Ask the advisor whether international students can apply.", missing: true };
}
const hasAmount = (x) => Boolean(x.stipend) || /\$\s?\d|\d[\d,]{3,}\s?(usd|cad|per|\/)/i.test(x.funding || "");
const isFunded = (x) => ["Funded", "Partially funded"].includes(x.funding_status) || Boolean(x.stipend) || Boolean(x.funding);

/* ---------- filters ---------- */
function readFilters() {
  const f = {};
  for (const id of FILTERS) { const n = $(id); f[id] = n.type === "checkbox" ? n.checked : n.value.trim(); }
  return f;
}
function writeUrl(f) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v && !(k === "sort" && v === "new")) p.set(k, v === true ? "1" : v);
  const qs = p.toString();
  history.replaceState(null, "", (qs ? `?${qs}` : location.pathname) + location.hash);
}
function restoreFromUrl() {
  const p = new URLSearchParams(location.search);
  for (const id of FILTERS) {
    if (!p.has(id)) continue;
    const n = $(id);
    if (n.type === "checkbox") n.checked = p.get(id) === "1"; else n.value = p.get(id);
  }
}
const isPast = (x) => Boolean(x.deadline) && x.deadline < todayISO();
const isPossible = (x) => x.category === "possible";
const viewOf = (x) => (isPast(x) ? "past" : isPossible(x) ? "possible" : "");

function matches(x, f, skip = {}) {
  if (!skip.view) {
    if (f.view === "saved") { if (!saved.has(x.id)) return false; }
    else if (viewOf(x) !== (f.view || "")) return false;
  }
  if (f.country && (x.country || "United States") !== f.country) return false;
  if (f.q) {
    const hay = [x.title, x.university, x.department, x.advisor, x.city, x.state, x.field, x.summary,
      (x.topics || []).join(" ")].join(" ").toLowerCase();
    if (!f.q.toLowerCase().split(/\s+/).every((w) => hay.includes(w))) return false;
  }
  if (!skip.field && f.field && x.field !== f.field) return false;
  if (f.degree) {
    if (f.degree === "MS" && !["MS", "MS or PhD"].includes(x.degree)) return false;
    if (f.degree === "PhD" && !["PhD", "MS or PhD"].includes(x.degree)) return false;
    if (["MS or PhD", "Graduate (unspecified)"].includes(f.degree) && x.degree !== f.degree) return false;
  }
  if (!skip.state && f.state && x.state !== f.state) return false;
  if (f.intl === "welcome" && x.international !== "Open to international applicants") return false;
  if (f.intl === "not-restricted" && x.international === "US citizens / permanent residents only") return false;
  if (f.funding === "funded" && !isFunded(x)) return false;
  if (f.funding === "amount" && !hasAmount(x)) return false;
  if (f.newonly && x.first_seen < weekAgo()) return false;
  return true;
}

/* ---------- field chips (counts follow the other filters) ---------- */
function drawChips(f) {
  const box = $("fields");
  const counts = new Map();
  for (const x of state.all) if (matches(x, f, { field: true })) counts.set(x.field, (counts.get(x.field) || 0) + 1);
  const total = [...counts.values()].reduce((a, b) => a + b, 0);
  const order = [...new Set(state.all.map((x) => x.field))].sort((a, b) => (counts.get(b) || 0) - (counts.get(a) || 0));
  const chip = (label, value, n) => {
    const b = el("button", "chip");
    b.type = "button";
    b.setAttribute("aria-pressed", String(f.field === value));
    if (value) {
      b.style.setProperty("--field", styleOf(value).color);
      const ic = el("span", "dotico"); ic.append(fieldIcon(value, 15)); b.append(ic);
    }
    b.append(el("span", "", label), el("span", "n", n));
    b.addEventListener("click", () => { $("field").value = f.field === value ? "" : value; update(); });
    return b;
  };
  box.replaceChildren(chip("All fields", "", total), ...order.filter((v) => counts.get(v) || v === f.field).map((v) => chip(v, v, counts.get(v) || 0)));
}

/* ---------- deadline ring ---------- */
function ring(x) {
  const wrap = el("span", "ring");
  const s = svgEl("svg", { viewBox: "0 0 52 52", "aria-hidden": "true" });
  s.append(svgEl("circle", { class: "track", cx: 26, cy: 26, r: 22 }));
  const bar = svgEl("circle", { class: "bar-c", cx: 26, cy: 26, r: 22 });
  s.append(bar);
  const num = el("span", "num");
  let fill = 0;
  if (x.deadline) {
    const left = daysUntil(x.deadline);
    if (left < 0) { num.append(el("span", "", "–")); fill = 0; }
    else if (left > 99) { num.append(el("span", "", "99+"), ); fill = 1; }
    else { const s1 = el("span", "", left); s1.append(el("small", "", left === 1 ? "day" : "days")); num.append(s1); fill = Math.min(left, 60) / 60; }
  } else {
    num.append(el("span", "", "∞"));
  }
  bar.dataset.fill = fill;
  wrap.append(s, num);
  return wrap;
}
function animateRings(root) {
  const go = () => root.querySelectorAll(".bar-c").forEach((c) => {
    c.style.strokeDashoffset = String(138.2 * (1 - Number(c.dataset.fill || 0)));
  });
  if (reduceMotion) go(); else requestAnimationFrame(() => requestAnimationFrame(go));
}

/* ---------- rows ---------- */
function fact(dl, label, value) {
  if (!value) return;
  const w = el("div");
  w.append(el("dt", "", label), el("dd", "", value));
  dl.append(w);
}
function callout(kind, label, iconPath, msg) {
  const c = el("div", `callout ${kind}${msg.missing ? " missing" : ""}`);
  const l = el("span", "lbl"); l.append(icon(iconPath), label);
  c.append(l, el("strong", "", msg.head));
  if (msg.more) c.append(el("span", "more", msg.more));
  return c;
}
function heartButton(x, cls = "heart") {
  const b = el("button", cls);
  b.type = "button";
  b.dataset.id = x.id;
  b.setAttribute("aria-label", `Save “${x.title}”`);
  b.setAttribute("aria-pressed", String(saved.has(x.id)));
  b.append(icon(HEART));
  b.addEventListener("click", (e) => {
    e.preventDefault(); e.stopPropagation();
    const on = saved.toggle(x.id);
    b.setAttribute("aria-pressed", String(on));
    b.classList.remove("pop"); void b.offsetWidth; b.classList.add("pop");
    toast(on ? "Saved. Find it under the Saved tab." : "Removed from saved");
    if ($("view").value === "saved") update();
    else drawTabCounts(readFilters());
  });
  return b;
}
function row(x, i) {
  const li = el("li", "item");
  li.style.setProperty("--field", styleOf(x.field).color);
  if (i !== null) { li.classList.add("reveal"); li.style.setProperty("--i", i); }
  const det = el("details");
  const sum = el("summary");
  const fi = el("span", "ficon"); fi.append(fieldIcon(x.field)); fi.title = x.field;

  const main = el("span", "main");
  const t = el("span", "title", x.title);
  if (x.first_seen >= weekAgo() && !isPast(x)) t.append(el("span", "new", "New"));
  const place = [x.city, x.state].filter(Boolean).join(", ");
  main.append(t, el("span", "where", [x.university, place].filter(Boolean).join(" · ")));
  const tags = el("span", "tags");
  tags.append(el("span", "tag degree", x.degree === "Graduate (unspecified)" ? "Graduate" : x.degree));
  tags.append(el("span", "tag field", x.field));
  if (x.stipend) tags.append(el("span", "tag money", x.stipend.length > 28 ? "Stipend listed" : x.stipend));
  else if (["Funded", "Partially funded"].includes(x.funding_status)) tags.append(el("span", "tag money", x.funding_status));
  if (x.tuition === "Covered") tags.append(el("span", "tag money", "Tuition covered"));
  if (x.international === "Open to international applicants") tags.append(el("span", "tag intl", "International welcome"));
  if (x.international === "US citizens / permanent residents only") tags.append(el("span", "tag us", x.country === "Canada" ? "Canadians only" : "US citizens only"));
  if (x.country === "Canada") tags.append(el("span", "tag ca", "Canada"));
  if (isPossible(x)) tags.append(el("span", "tag maybe", "Possibly related"));
  main.append(tags);

  const due = el("span", "due");
  const dt = el("span", "due-text");
  if (x.deadline) {
    const left = daysUntil(x.deadline);
    dt.append(el("span", "due-date", shortDate(x.deadline, new Date(x.deadline).getFullYear() !== new Date().getFullYear())));
    if (left < 0) { li.classList.add("is-past"); dt.append(el("span", "due-left", left === -1 ? "passed yesterday" : `passed ${-left} days ago`)); }
    else {
      dt.append(el("span", "due-left", left === 0 ? "closes today" : left === 1 ? "1 day left" : `${left} days left`));
      if (left <= 3) li.classList.add("is-hot"); else if (left <= 14) li.classList.add("is-soon");
    }
  } else {
    li.classList.add("is-rolling");
    dt.append(el("span", "due-date", /until filled|rolling/i.test(x.deadline_note || "") ? "Until filled" : "No deadline"));
    dt.append(el("span", "due-left", "rolling review"));
  }
  due.append(dt, ring(x));
  sum.append(fi, main, due, heartButton(x));

  // details, built only when opened (keeps the page fast)
  const body = el("div", "body");
  det.addEventListener("toggle", () => { if (det.open && !body.childElementCount) fillBody(body, x); }, { once: false });
  det.append(sum, body);
  li.append(det);
  return li;
}
function fillBody(body, x) {
  const callouts = el("div", "callouts");
  callouts.append(
    callout("fund", "Funding", "M12 3v18M16.5 7.5c0-1.7-2-3-4.5-3s-4.5 1.3-4.5 3 1.5 2.7 4.5 3.3 4.5 1.6 4.5 3.4-2 3.3-4.5 3.3-4.5-1.4-4.5-3.2", fundingMessage(x)),
    callout("elig", "Who can apply", "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3.5 9h17M3.5 15h17M12 3c2.5 2.7 3.5 5.7 3.5 9s-1 6.3-3.5 9c-2.5-2.7-3.5-5.7-3.5-9s1-6.3 3.5-9z", eligibilityMessage(x)),
  );
  body.append(callouts);
  if (x.summary) body.append(el("p", "summary", x.summary));
  const dl = el("dl", "facts");
  fact(dl, "Deadline", x.deadline ? shortDate(x.deadline, true) + (x.deadline_note ? ` (${x.deadline_note})` : "") : (x.deadline_note || "Not stated"));
  fact(dl, "Starts", x.start_term);
  fact(dl, "Advisor", x.advisor);
  fact(dl, "Department", x.department);
  fact(dl, "How to apply", x.how_to_apply);
  if (dl.childElementCount) body.append(dl);

  if ((x.topics || []).length) {
    const topics = el("div", "topics");
    for (const t of x.topics) {
      const b = el("button", "topic", t);
      b.type = "button";
      b.title = `Search for “${t}”`;
      b.addEventListener("click", () => { $("q").value = t; update(); $("list-top").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" }); });
      topics.append(b);
    }
    body.append(topics);
  }
  const actions = el("div", "actions");
  const url = safeUrl(x.url);
  if (url) {
    const a = el("a", "btn btn-primary", "Read the full posting");
    a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
    a.append(icon("M7 17 17 7M9 7h8v8"));
    actions.append(a);
  }
  const page = el("a", "btn", "Details and share");
  page.href = `p/${encodeURIComponent(x.id)}/`;
  page.prepend(icon("M4 12v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7M16 6l-4-4-4 4M12 2v13"));
  actions.append(page);
  if (x.deadline && daysUntil(x.deadline) >= 0) {
    const c = el("button", "btn", "Add deadline to calendar");
    c.type = "button";
    const cal = svgEl("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" });
    cal.innerHTML = '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>';
    c.prepend(cal);
    c.addEventListener("click", () => calendar({ id: x.id, title: x.title, date: x.deadline,
      url: new URL(`p/${x.id}/`, location.href).href, university: x.university }));
    actions.append(c);
  }
  const rep = el("a", "report", "Report a problem");
  rep.href = issueUrl("listing-problem.yml", { title: `Problem with listing: ${x.title}`.slice(0, 200), listing: `${x.title} | ${x.url} | id ${x.id}` });
  rep.target = "_blank"; rep.rel = "noopener";
  actions.append(rep);
  body.append(actions);
  const via = (x.sources || []).join(", ");
  body.append(el("p", "meta", `Found ${shortDate(x.first_seen, true)} on ${via || "the web"}. Last checked ${shortDate(x.last_checked, true)}.`));
}

/* ---------- main update ---------- */
function drawTabCounts(f) {
  for (const [id, view] of [["tab-open", ""], ["tab-possible", "possible"], ["tab-past", "past"], ["tab-saved", "saved"]]) {
    const tab = $(id);
    tab.setAttribute("aria-selected", String((f.view || "") === view));
    tab.querySelector(".n").textContent = state.all.filter((x) => matches(x, { ...f, view })).length;
  }
}
function activeFilterCount(f) {
  return ["q", "field", "degree", "country", "state", "intl", "funding", "newonly"].filter((k) => f[k]).length;
}
function update(opts = {}) {
  const f = readFilters();
  writeUrl(f);
  let rows = state.all.filter((x) => matches(x, f));
  if (f.view === "past") rows.sort((a, b) => b.deadline.localeCompare(a.deadline));
  else if (f.sort === "deadline") rows.sort((a, b) => (a.deadline || "9999").localeCompare(b.deadline || "9999"));
  else rows.sort((a, b) => b.first_seen.localeCompare(a.first_seen) || (a.deadline || "9999").localeCompare(b.deadline || "9999"));
  state.shown = rows;
  state.limit = PAGE_SIZE;
  drawChips(f);
  const nActive = activeFilterCount(f);
  $("reset").hidden = nActive === 0;
  $("filter-n").hidden = nActive === 0;
  $("filter-n").textContent = nActive;
  const view = f.view || "";
  const word = view === "past" ? "past the deadline" : view === "possible" ? "possibly related" : view === "saved" ? "saved" : "open";
  $("count").textContent = nActive ? `${plural(rows.length, "position")} match` : view === "saved" ? plural(rows.length, "saved position")
    : view === "past" ? `${plural(rows.length, "position")} past the deadline` : view === "possible" ? plural(rows.length, "possibly related position")
    : plural(rows.length, "open position");
  const sub = $("count-sub");
  sub.hidden = !nActive;
  if (nActive) sub.textContent = `Showing ${word} positions${f.state ? " in " + f.state : ""}${f.field ? " in " + f.field : ""}${f.q ? ` for “${f.q}”` : ""}.`;
  $("past-note").hidden = view !== "past";
  $("possible-note").hidden = view !== "possible";
  $("saved-note").hidden = view !== "saved";
  $("sort").disabled = view === "past";
  $("q-clear").hidden = !f.q;
  drawTabCounts(f);
  draw(opts.reveal);
  drawMap(f);
  if (view === "saved") {
    const gone = saved.all().filter((id) => !state.all.some((x) => x.id === id));
    if (gone.length) {
      sub.hidden = false;
      sub.textContent = `${plural(gone.length, "saved position")} ${gone.length === 1 ? "is" : "are"} no longer listed. Its page still shows the details.`;
      const links = gone.slice(0, 10).map((id) => { const a = el("a", "", "open"); a.href = `p/${id}/`; return a; });
      if (links.length) { sub.append(" "); links.forEach((a, k) => { sub.append(a); if (k < links.length - 1) sub.append(", "); }); }
    }
  }
}
function draw(reveal) {
  const animate = reveal || state.firstDraw;
  state.firstDraw = false;
  const list = $("list");
  list.replaceChildren(...state.shown.slice(0, state.limit).map((x, i) => row(x, animate && !reduceMotion ? i : null)));
  animateRings(list);
  $("empty").hidden = state.shown.length !== 0 || state.all.length === 0;
  if (!$("empty").hidden) $("empty").textContent = readFilters().view === "saved"
    ? "Nothing saved yet. Tap the heart on any position to keep it here."
    : "Nothing matches these filters. Remove a filter or try a broader word.";
  $("more").hidden = state.shown.length <= state.limit;
  $("more").textContent = `Show ${Math.min(PAGE_SIZE, state.shown.length - state.limit)} more`;
}

/* ---------- map ---------- */
function buildMap(geo) {
  const svg = $("map");
  svg.setAttribute("viewBox", `0 0 ${geo.w} ${geo.h}`);
  const defs = svgEl("defs");
  defs.innerHTML = '<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3.2"/></filter>';
  svg.append(defs);
  const regions = svgEl("g", { class: "regions" });
  const byName = new Map();
  for (const r of geo.regions) {
    const p = svgEl("path", { d: r.d, class: "region", "data-name": r.name });
    regions.append(p);
    byName.set(r.name, { ...r, el: p });
  }
  const glow = svgEl("g", { class: "glow", "aria-hidden": "true" });
  const dots = svgEl("g", { class: "dots", "aria-hidden": "true" });
  svg.append(regions, glow, dots);
  state.map = { svg, geo, byName, glow, dots };

  const tip = $("map-tip"), card = $("map-card");
  const show = (p, evt) => {
    const name = p.dataset.name, n = Number(p.dataset.n || 0);
    if (!n) { tip.classList.remove("on"); return; }
    tip.replaceChildren(document.createTextNode(name), el("small", "", `${plural(n, "position")} · tap to see`));
    const box = card.getBoundingClientRect();
    const x = evt && evt.clientX ? evt.clientX - box.left : p.getBoundingClientRect().left - box.left + p.getBoundingClientRect().width / 2;
    const y = evt && evt.clientY ? evt.clientY - box.top : p.getBoundingClientRect().top - box.top;
    tip.style.left = `${x}px`; tip.style.top = `${y}px`;
    tip.classList.add("on");
  };
  regions.addEventListener("pointermove", (e) => { if (e.target.classList.contains("has")) show(e.target, e); else tip.classList.remove("on"); });
  regions.addEventListener("pointerleave", () => tip.classList.remove("on"));
  regions.addEventListener("focusin", (e) => { if (e.target.classList.contains("has")) show(e.target); });
  regions.addEventListener("focusout", () => tip.classList.remove("on"));
  const pick = (p) => {
    if (!p.classList.contains("has")) return;
    const r = state.map.byName.get(p.dataset.name);
    const same = $("state").value === r.name;
    $("country").value = same ? "" : r.country;
    fillStates();
    $("state").value = same ? "" : r.name;
    tip.classList.remove("on");
    update();
    if (!same) $("list-top").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" });
  };
  regions.addEventListener("click", (e) => pick(e.target));
  regions.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.classList.contains("has")) { e.preventDefault(); pick(e.target); } });
  $("map-chip").addEventListener("click", () => { $("state").value = ""; $("country").value = ""; fillStates(); update(); });
}
function drawMap(f) {
  const m = state.map;
  if (!m) return;
  // the map shows what the other filters allow, in every state, so it doubles as a guide
  const pool = state.all.filter((x) => matches(x, f, { state: true }));
  const groups = new Map();
  for (const x of pool) { if (!x.state) continue; if (!groups.has(x.state)) groups.set(x.state, []); groups.get(x.state).push(x); }
  for (const [name, r] of m.byName) {
    const n = (groups.get(name) || []).length;
    r.el.dataset.n = n;
    r.el.classList.toggle("has", n > 0);
    r.el.classList.toggle("is-selected", f.state === name);
    r.el.classList.toggle("is-dim", Boolean(f.state) && f.state !== name);
    if (n) { r.el.setAttribute("tabindex", "0"); r.el.setAttribute("role", "button"); r.el.setAttribute("aria-label", `${name}: ${plural(n, "position")}`); }
    else { r.el.removeAttribute("tabindex"); r.el.removeAttribute("role"); r.el.removeAttribute("aria-label"); }
  }
  const dots = [], glows = [];
  const fresh = new Date(Date.now() - 3 * DAY).toISOString().slice(0, 10);
  let pulses = 0, k = 0;
  const W = m.geo.w, H = m.geo.h;
  for (const [name, list] of groups) {
    const r = m.byName.get(name);
    if (!r) continue;
    list.sort((a, b) => b.first_seen.localeCompare(a.first_seen));
    list.forEach((x, i) => {
      const rad = 5.6 * Math.sqrt(i + 0.6), ang = i * 2.39996;
      const cx = Math.min(W - 6, Math.max(6, r.x + rad * Math.cos(ang)));
      const cy = Math.min(H - 6, Math.max(6, r.y + rad * Math.sin(ang)));
      const cls = `dot${x.degree === "MS" ? " ms" : ""}${state.mapDrawn ? "" : " enter"}`;
      const d = svgEl("circle", { cx: cx.toFixed(1), cy: cy.toFixed(1), r: 3.4, class: cls });
      d.style.setProperty("--d", `${(k * 12) % 900}ms`);
      if (f.state && f.state !== name) d.style.opacity = ".25";
      dots.push(d);
      glows.push(svgEl("circle", { cx: cx.toFixed(1), cy: cy.toFixed(1), r: 5, class: d.getAttribute("class") }));
      if (x.first_seen >= fresh && pulses < 14 && !isPast(x)) {
        const p = svgEl("circle", { cx: cx.toFixed(1), cy: cy.toFixed(1), r: 3.4, class: "pulse on" });
        p.style.setProperty("--d", `${(pulses * 380) % 2600}ms`);
        dots.push(p); pulses += 1;
      }
      k += 1;
    });
  }
  m.dots.replaceChildren(...dots);
  m.glow.replaceChildren(...glows);
  state.mapDrawn = true;
  const chip = $("map-chip");
  chip.hidden = !f.state;
  if (f.state) chip.querySelector("span").textContent = `Showing ${f.state}`;
  $("map-hint").textContent = pool.length ? "Tap a state or province to see its positions" : "No positions match these filters";
}

/* ---------- hero extras ---------- */
function countUp(node, to) {
  if (reduceMotion || to < 5) { node.textContent = to.toLocaleString(); return; }
  const start = performance.now(), dur = 1100;
  const step = (t) => {
    const p = Math.min(1, (t - start) / dur), e = 1 - Math.pow(1 - p, 3);
    node.textContent = Math.round(to * e).toLocaleString();
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function drawStats() {
  const open = state.all.filter((x) => viewOf(x) === "");
  const vals = {
    open: open.length,
    unis: new Set(open.map((x) => x.university.toLowerCase())).size,
    places: new Set(open.map((x) => x.state).filter(Boolean)).size,
    week: open.filter((x) => x.first_seen >= weekAgo()).length,
  };
  document.querySelectorAll("[data-count]").forEach((n) => countUp(n, vals[n.dataset.count] || 0));
}
function drawQuick() {
  const counts = new Map();
  for (const x of state.all) if (viewOf(x) === "") for (const t of x.topics || []) {
    const k = t.trim().toLowerCase();
    if (k.length > 2 && k.length < 26) counts.set(k, (counts.get(k) || 0) + 1);
  }
  const top = [...counts.entries()].filter(([, n]) => n > 1).sort((a, b) => b[1] - a[1]).slice(0, 6).map(([k]) => k);
  const box = $("quick");
  if (!top.length) { box.replaceChildren(); return; }
  box.replaceChildren(el("span", "", "Popular:"), ...top.map((t) => {
    const b = el("button", "", t); b.type = "button";
    b.addEventListener("click", () => { $("q").value = t; update({ reveal: true }); $("list-top").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" }); });
    return b;
  }));
}
function drawSoon() {
  const soon = state.all.filter((x) => viewOf(x) === "" && x.deadline && daysUntil(x.deadline) >= 0 && daysUntil(x.deadline) <= 14)
    .sort((a, b) => a.deadline.localeCompare(b.deadline));
  $("soon-wrap").hidden = soon.length === 0;
  $("soon").replaceChildren(...soon.slice(0, 16).map((x) => {
    const left = daysUntil(x.deadline);
    const a = el("a", "soon-card");
    a.href = `p/${encodeURIComponent(x.id)}/`;
    a.style.setProperty("--field", styleOf(x.field).color);
    const top = el("span", "row");
    const fi = el("span", "ficon ficon-sm"); fi.append(fieldIcon(x.field, 19));
    top.append(el("span", "kicker", x.degree === "Graduate (unspecified)" ? "Graduate" : x.degree), fi);
    const when = el("span", `when${left <= 3 ? " hot" : ""}`, `${shortDate(x.deadline)} · ${left === 0 ? "closes today" : left === 1 ? "1 day left" : `${left} days left`}`);
    a.append(top, el("span", "t", x.title), el("span", "u", x.university), when);
    return a;
  }));
}

// States and provinces, grouped by country. Picking a country narrows the list.
function fillStates() {
  const s = $("state"), keep = s.value, country = $("country").value;
  s.replaceChildren(Object.assign(el("option", "", "All"), { value: "" }));
  for (const c of ["United States", "Canada"]) {
    if (country && country !== c) continue;
    const names = [...new Set(state.all.filter((x) => (x.country || "United States") === c).map((x) => x.state).filter(Boolean))].sort();
    if (!names.length) continue;
    const group = document.createElement("optgroup");
    group.label = c;
    for (const v of names) { const o = el("option", "", v); o.value = v; group.append(o); }
    s.append(group);
  }
  s.value = [...s.options].some((o) => o.value === keep) ? keep : "";
}

async function getJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status} for ${url}`);
  return r.json();
}
async function load() {
  const sub = issueUrl("submit-position.yml", {});
  $("submit-link").href = sub;
  $("submit-top").href = sub;
  $("repo-link").href = `https://github.com/${REPO}`;
  try {
    const [data, fields, geo] = await Promise.all([
      getJSON(`data/listings.json?v=${Date.now()}`), getJSON("assets/fields.json?v=6"), getJSON("assets/map.json?v=6").catch(() => null)]);
    state.styles = fields.fields; state.icons = fields.icons;
    state.all = Array.isArray(data.listings) ? data.listings : [];
    if (geo) buildMap(geo); else $("map-card").hidden = true;
    fillStates();
    restoreFromUrl();
    fillStates();
    restoreFromUrl();
    if (!state.all.length) {
      $("notice").hidden = false;
      $("notice").textContent = "Positions will appear here as soon as the first daily update finishes. Check back within the hour.";
    }
    if (data.last_updated) {
      $("updated").textContent = `Last updated ${data.last_updated}.`;
      $("eyebrow").textContent = `Updated ${data.last_updated.split(" ")[0] === todayISO() ? "this morning" : "every morning"} · United States and Canada`;
    }
    drawStats();
    drawQuick();
    drawSoon();
    update();
    if (location.hash === "#list-top") $("list-top").scrollIntoView();
  } catch (err) {
    console.error(err);
    $("notice").hidden = false;
    $("notice").textContent = "The list of positions could not be loaded. Refresh the page, or try again in a few minutes.";
  }
}

/* ---------- headline: cycles through the fields this site covers ---------- */
const ROT = ["Soil Science", "Forestry", "Crop Science", "Horticulture", "Wildlife Ecology", "Plant Breeding",
  "Fisheries", "Agronomy", "Water Resources", "Animal Science", "Food Science", "Entomology", "Climate Science",
  "Remote Sensing", "Agricultural Economics", "Rangeland Ecology", "Plant Pathology"];
function fitRot() {
  const r = $("rot");
  if (!r) return;
  r.style.fontSize = "";
  const room = r.parentElement.clientWidth, need = r.scrollWidth;
  if (need > room) r.style.fontSize = `${Math.floor((room / need) * 100)}%`;
}
window.addEventListener("resize", fitRot);
function rotateHeadline() {
  const r = $("rot");
  if (!r) return;
  fitRot();
  if (reduceMotion) return;
  let i = 0;
  setInterval(() => {
    if (document.hidden) return;
    r.classList.add("out");
    setTimeout(() => {
      i = (i + 1) % ROT.length;
      r.textContent = ROT[i];
      fitRot();
      r.classList.remove("out"); r.classList.add("in");
      void r.offsetWidth;
      r.classList.remove("in");
    }, 420);
  }, 2400);
}
rotateHeadline();

/* ---------- wiring ---------- */
for (const tab of document.querySelectorAll(".tab")) {
  tab.addEventListener("click", () => { $("view").value = tab.dataset.view; update({ reveal: true }); });
}
$("country").addEventListener("change", fillStates);
let typing;
$("q").addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(update, 120); });
for (const id of FILTERS) if (!["field", "view", "q"].includes(id)) $(id).addEventListener("change", () => update());
$("q-clear").addEventListener("click", () => { $("q").value = ""; update(); $("q").focus(); });
$("more").addEventListener("click", () => {
  const from = state.limit;
  state.limit += PAGE_SIZE;
  const list = $("list");
  list.append(...state.shown.slice(from, state.limit).map((x, i) => row(x, reduceMotion ? null : i)));
  animateRings(list);
  $("more").hidden = state.shown.length <= state.limit;
  $("more").textContent = `Show ${Math.min(PAGE_SIZE, state.shown.length - state.limit)} more`;
});
$("reset").addEventListener("click", () => {
  for (const id of FILTERS) {
    if (id === "view") continue;  // stay on the current tab
    const n = $(id); if (n.type === "checkbox") n.checked = false; else n.value = id === "sort" ? "new" : "";
  }
  fillStates();
  update();
});
$("filters-toggle").addEventListener("click", () => {
  const open = $("filters").classList.toggle("open");
  $("filters-toggle").setAttribute("aria-expanded", String(open));
});
$("nav-saved").addEventListener("click", (e) => {
  e.preventDefault();
  $("view").value = "saved";
  update({ reveal: true });
  $("list-top").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" });
});
document.querySelectorAll("[data-scroll]").forEach((b) => b.addEventListener("click", () => {
  const t = $("soon"); t.scrollBy({ left: Number(b.dataset.scroll) * t.clientWidth * 0.8, behavior: reduceMotion ? "auto" : "smooth" });
}));
load();
