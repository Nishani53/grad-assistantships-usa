// Grad Assistantships USA: website logic. Plain JavaScript, no build step.
// The GitHub repository that holds this site (used for the Submit / Report links).
const REPO = "Nishani53/grad-assistantships-usa";

const PAGE_SIZE = 40;
const $ = (id) => document.getElementById(id);
const state = { all: [], shown: [], limit: PAGE_SIZE };
const FILTERS = ["q", "field", "degree", "country", "state", "intl", "funding", "sort", "newonly", "view"];

const DAY = 86400000;
const todayISO = () => new Date().toISOString().slice(0, 10);
const weekAgo = () => new Date(Date.now() - 7 * DAY).toISOString().slice(0, 10);
const daysUntil = (iso) => Math.round((new Date(iso + "T12:00:00") - new Date(todayISO() + "T12:00:00")) / DAY);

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
function shortDate(iso, withYear) {
  const d = new Date(iso + "T12:00:00");
  return d.toLocaleDateString("en-US", withYear ? { month: "short", day: "numeric", year: "numeric" } : { month: "short", day: "numeric" });
}
function issueUrl(template, fields) {
  const p = new URLSearchParams({ template, ...fields });
  return `https://github.com/${REPO}/issues/new?${p}`;
}
const plural = (n, word) => `${n.toLocaleString()} ${word}${n === 1 ? "" : "s"}`;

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
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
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

function matches(x, f, skipField, skipView) {
  if (!skipView && viewOf(x) !== (f.view || "")) return false;
  if (f.country && (x.country || "United States") !== f.country) return false;
  if (f.q) {
    const hay = [x.title, x.university, x.department, x.advisor, x.city, x.state, x.field, x.summary,
      (x.topics || []).join(" ")].join(" ").toLowerCase();
    if (!f.q.toLowerCase().split(/\s+/).every((w) => hay.includes(w))) return false;
  }
  if (!skipField && f.field && x.field !== f.field) return false;
  if (f.degree) {
    if (f.degree === "MS" && !["MS", "MS or PhD"].includes(x.degree)) return false;
    if (f.degree === "PhD" && !["PhD", "MS or PhD"].includes(x.degree)) return false;
    if (["MS or PhD", "Graduate (unspecified)"].includes(f.degree) && x.degree !== f.degree) return false;
  }
  if (f.state && x.state !== f.state) return false;
  if (f.intl === "welcome" && x.international !== "Open to international applicants") return false;
  if (f.intl === "not-restricted" && x.international === "US citizens / permanent residents only") return false;
  if (f.funding === "funded" && !["Funded", "Partially funded"].includes(x.funding_status) && !x.funding) return false;
  if (f.newonly && x.first_seen < weekAgo()) return false;
  return true;
}

/* ---------- field chips (counts follow the other filters) ---------- */
function drawChips(f) {
  const box = $("fields");
  const counts = new Map();
  for (const x of state.all) if (matches(x, f, true)) counts.set(x.field, (counts.get(x.field) || 0) + 1);
  const total = [...counts.values()].reduce((a, b) => a + b, 0);
  const order = [...new Set(state.all.map((x) => x.field))].sort((a, b) => (counts.get(b) || 0) - (counts.get(a) || 0));
  const chip = (label, value, n) => {
    const b = el("button", "chip");
    b.type = "button";
    b.setAttribute("aria-pressed", String(f.field === value));
    b.append(el("span", "", label), el("span", "n", n));
    b.addEventListener("click", () => { $("field").value = f.field === value ? "" : value; update(); });
    return b;
  };
  box.replaceChildren(chip("All fields", "", total), ...order.filter((v) => counts.get(v) || v === f.field).map((v) => chip(v, v, counts.get(v) || 0)));
}

/* ---------- rows ---------- */
function fact(dl, label, value) {
  if (!value) return;
  const w = el("div");
  w.append(el("dt", "", label), el("dd", "", value));
  dl.append(w);
}
function row(x) {
  const node = $("row-tpl").content.firstElementChild.cloneNode(true);
  const title = node.querySelector(".title");
  title.textContent = x.title;
  if (x.first_seen >= weekAgo()) title.append(el("span", "new", "new"));

  const place = [x.city, x.state].filter(Boolean).join(", ");
  node.querySelector(".where").textContent = [x.university, place].filter(Boolean).join(", ");

  const tags = node.querySelector(".tags");
  tags.append(el("span", "tag degree", x.degree === "Graduate (unspecified)" ? "Graduate" : x.degree));
  tags.append(el("span", "tag", x.field));
  if (x.international === "Open to international applicants") tags.append(el("span", "tag intl", "International welcome"));
  if (x.international === "US citizens / permanent residents only") tags.append(el("span", "tag us", x.country === "Canada" ? "Canadians only" : "US citizens only"));
  if (x.country === "Canada") tags.append(el("span", "tag ca", "Canada"));
  if (isPossible(x)) tags.append(el("span", "tag maybe", "Possibly related"));
  if (["Funded", "Partially funded"].includes(x.funding_status)) tags.append(el("span", "tag", x.funding_status));

  const dDate = node.querySelector(".due-date"), dLeft = node.querySelector(".due-left");
  if (x.deadline) {
    const left = daysUntil(x.deadline);
    dDate.textContent = shortDate(x.deadline, new Date(x.deadline).getFullYear() !== new Date().getFullYear());
    if (left < 0) {
      node.classList.add("past");
      dLeft.textContent = left === -1 ? "passed yesterday" : `passed ${-left} days ago`;
    } else {
      dLeft.textContent = left === 0 ? "closes today" : left === 1 ? "1 day left" : `${left} days left`;
      if (left <= 14) node.classList.add("soon");
    }
  } else {
    node.classList.add("open-ended");
    dDate.textContent = /until filled|rolling/i.test(x.deadline_note || "") ? "Open until filled" : "No deadline given";
  }

  const summary = node.querySelector(".summary");
  if (x.summary) summary.textContent = x.summary; else summary.remove();

  const dl = node.querySelector(".facts");
  fact(dl, "Deadline", x.deadline ? shortDate(x.deadline, true) + (x.deadline_note ? ` (${x.deadline_note})` : "") : (x.deadline_note || "Not stated"));
  fact(dl, "Funding", x.funding || x.funding_status || "Not stated");
  fact(dl, "Starts", x.start_term);
  fact(dl, "Advisor", x.advisor);
  fact(dl, "Department", x.department);
  fact(dl, "International applicants", x.international === "Not stated" ? "Not stated, ask the advisor" : x.international);
  fact(dl, "How to apply", x.how_to_apply);

  const topics = node.querySelector(".topics");
  for (const t of x.topics || []) {
    const b = el("button", "topic", t);
    b.type = "button";
    b.title = `Search for “${t}”`;
    b.addEventListener("click", () => { $("q").value = t; update(); $("q").scrollIntoView({ behavior: "smooth", block: "center" }); });
    topics.append(b);
  }
  if (!topics.children.length) topics.remove();

  const open = node.querySelector(".open");
  const url = safeUrl(x.url);
  if (url) open.href = url; else open.remove();
  node.querySelector(".report").href = issueUrl("listing-problem.yml",
    { title: `Problem with listing: ${x.title}`.slice(0, 200), listing: `${x.title} | ${x.url} | id ${x.id}` });

  const via = (x.sources || []).join(", ");
  node.querySelector(".meta").textContent =
    `Found ${shortDate(x.first_seen, true)} on ${via || "the web"}. Last checked ${shortDate(x.last_checked, true)}.`;
  return node;
}

function update() {
  const f = readFilters();
  writeUrl(f);
  let rows = state.all.filter((x) => matches(x, f));
  if (f.view === "past") rows.sort((a, b) => b.deadline.localeCompare(a.deadline));
  else if (f.sort === "deadline") rows.sort((a, b) => (a.deadline || "9999").localeCompare(b.deadline || "9999"));
  else rows.sort((a, b) => b.first_seen.localeCompare(a.first_seen) || (a.deadline || "9999").localeCompare(b.deadline || "9999"));
  state.shown = rows;
  state.limit = PAGE_SIZE;
  drawChips(f);
  const active = FILTERS.some((k) => !["sort", "view"].includes(k) && f[k]);
  $("reset").hidden = !active;
  const past = f.view === "past", possible = f.view === "possible";
  $("count").textContent = active ? `${plural(rows.length, "position")} match these filters`
    : past ? `${plural(rows.length, "position")} past the deadline`
    : possible ? `${plural(rows.length, "possibly related position")}` : plural(rows.length, "open position");
  $("past-note").hidden = !past;
  $("possible-note").hidden = !possible;
  $("sort").disabled = past;
  for (const [id, view] of [["tab-open", ""], ["tab-possible", "possible"], ["tab-past", "past"]]) {
    const tab = $(id);
    tab.setAttribute("aria-selected", String(f.view === view));
    tab.querySelector(".n").textContent = state.all.filter((x) => matches(x, { ...f, view }, false, false)).length;
  }
  draw();
}
function draw() {
  $("list").replaceChildren(...state.shown.slice(0, state.limit).map(row));
  $("empty").hidden = state.shown.length !== 0 || state.all.length === 0;
  $("more").hidden = state.shown.length <= state.limit;
  $("more").textContent = `Show ${Math.min(PAGE_SIZE, state.shown.length - state.limit)} more`;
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

async function load() {
  const sub = issueUrl("submit-position.yml", {});
  $("submit-link").href = sub;
  $("submit-top").href = sub;
  $("submit-top").target = "_blank";
  $("repo-link").href = `https://github.com/${REPO}`;
  try {
    const res = await fetch(`data/listings.json?v=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.all = Array.isArray(data.listings) ? data.listings : [];
    fillStates();

    const openNow = state.all.filter((x) => viewOf(x) === "");
    const n = openNow.length;
    const fresh = openNow.filter((x) => x.first_seen >= weekAgo()).length;
    const tally = $("tally");
    tally.replaceChildren();
    if (n) {
      tally.append(el("strong", "", plural(n, "open position")), ` right now, ${fresh.toLocaleString()} added this week.`);
    } else {
      tally.textContent = "The first daily update is still running.";
      $("notice").hidden = false;
      $("notice").textContent = "Positions will appear here as soon as the first daily update finishes. Check back within the hour.";
    }
    if (data.last_updated) $("updated").textContent = `Last updated ${data.last_updated}.`;
    restoreFromUrl();
    update();
  } catch (err) {
    console.error(err);
    $("tally").textContent = "";
    $("notice").hidden = false;
    $("notice").textContent = "The list of positions could not be loaded. Refresh the page, or try again in a few minutes.";
  }
}

for (const tab of document.querySelectorAll(".tab")) {
  tab.addEventListener("click", () => { $("view").value = tab.dataset.view; update(); });
}
$("country").addEventListener("change", fillStates);
for (const id of FILTERS) if (!["field", "view"].includes(id)) $(id).addEventListener(id === "q" ? "input" : "change", update);
$("more").addEventListener("click", () => { state.limit += PAGE_SIZE; draw(); });
$("reset").addEventListener("click", () => {
  for (const id of FILTERS) {
    if (id === "view") continue;  // stay on the current tab
    const n = $(id); if (n.type === "checkbox") n.checked = false; else n.value = id === "sort" ? "new" : "";
  }
  update();
});
load();
