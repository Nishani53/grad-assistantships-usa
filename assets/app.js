// Grad Assistantships USA - website logic. No frameworks, no build step.
// Set this to "your-github-name/your-repo-name" so the Submit / Report links work.
const REPO = "OWNER/REPO";

const PAGE_SIZE = 30;
const $ = (id) => document.getElementById(id);
const state = { all: [], shown: [], limit: PAGE_SIZE };
const FILTERS = ["q", "field", "degree", "state", "intl", "funding", "sort", "newonly", "hasdeadline"];

const todayISO = () => new Date().toISOString().slice(0, 10);
const daysBetween = (a, b) => Math.round((new Date(b) - new Date(a)) / 86400000);
const weekAgo = () => new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10);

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
function prettyDate(iso) {
  if (!iso) return "";
  const d = new Date(iso + "T12:00:00");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}
// Opens one of the issue forms in .github/ISSUE_TEMPLATE (forms apply their labels for every visitor).
function issueUrl(template, fields) {
  if (!REPO || REPO.includes("OWNER")) return null;
  const p = new URLSearchParams({ template, ...fields });
  return `https://github.com/${REPO}/issues/new?${p}`;
}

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
function matches(x, f) {
  if (f.q) {
    const hay = [x.title, x.university, x.department, x.advisor, x.city, x.state, x.field, x.summary,
      (x.topics || []).join(" ")].join(" ").toLowerCase();
    if (!f.q.toLowerCase().split(/\s+/).every((w) => hay.includes(w))) return false;
  }
  if (f.field && x.field !== f.field) return false;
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
  if (f.hasdeadline && !x.deadline) return false;
  return true;
}

/* ---------- rendering ---------- */
function fact(dl, label, value, wide) {
  if (!value) return;
  const w = el("div", wide ? "wide" : "");
  w.append(el("dt", "", label), el("dd", "", value));
  dl.append(w);
}
function card(x) {
  const node = $("card-tpl").content.firstElementChild.cloneNode(true);
  const badges = node.querySelector(".badges");
  if (x.first_seen >= weekAgo()) badges.append(el("span", "badge new", "New"));
  badges.append(el("span", "badge", x.degree === "Graduate (unspecified)" ? "Graduate" : x.degree));
  badges.append(el("span", "badge light", x.field));
  if (x.deadline) {
    const left = daysBetween(todayISO(), x.deadline);
    if (left >= 0 && left <= 14) badges.append(el("span", "badge soon", left === 0 ? "Closes today" : `Closes in ${left} day${left === 1 ? "" : "s"}`));
  }
  if (x.international === "Open to international applicants") badges.append(el("span", "badge intl", "International welcome"));

  node.querySelector(".title").textContent = x.title;
  const where = [x.university, x.department].filter(Boolean).join(" · ");
  const place = [x.city, x.state].filter(Boolean).join(", ");
  node.querySelector(".where").textContent = [where, place].filter(Boolean).join(" — ");
  const summary = node.querySelector(".summary");
  if (x.summary) summary.textContent = x.summary; else summary.remove();

  const dl = node.querySelector(".facts");
  fact(dl, "Deadline", x.deadline ? prettyDate(x.deadline) : (x.deadline_note || "Not stated"));
  fact(dl, "Funding", x.funding || x.funding_status || "Not stated");
  fact(dl, "Start", x.start_term);
  fact(dl, "Advisor", x.advisor);
  fact(dl, "International students", x.international === "Not stated" ? "Not stated — ask the advisor" : x.international, true);
  if (x.deadline && x.deadline_note) fact(dl, "Note", x.deadline_note, true);
  if (x.how_to_apply) fact(dl, "How to apply", x.how_to_apply, true);

  const topics = node.querySelector(".topics");
  for (const t of x.topics || []) {
    const b = el("button", "topic", t); b.type = "button";
    b.addEventListener("click", () => { $("q").value = t; update(); window.scrollTo({ top: $("q").offsetTop - 20, behavior: "smooth" }); });
    topics.append(b);
  }
  if (!topics.children.length) topics.remove();

  const link = node.querySelector(".btn");
  const url = safeUrl(x.url);
  if (url) link.href = url; else link.remove();
  const rep = node.querySelector(".report");
  const r = issueUrl("listing-problem.yml", { title: `Problem with listing: ${x.title}`.slice(0, 200), listing: `${x.title} | ${x.url} | id ${x.id}` });
  if (r) rep.href = r; else rep.remove();

  const via = (x.sources || []).join(", ");
  node.querySelector(".meta").textContent =
    `Found ${prettyDate(x.first_seen)} via ${via || "web"} · last checked ${prettyDate(x.last_checked)}` +
    (x.checked_by === "rules" ? " · checked by keyword rules" : "");
  return node;
}

function update() {
  const f = readFilters();
  writeUrl(f);
  let rows = state.all.filter((x) => matches(x, f));
  if (f.sort === "deadline") rows.sort((a, b) => (a.deadline || "9999").localeCompare(b.deadline || "9999"));
  else rows.sort((a, b) => b.first_seen.localeCompare(a.first_seen) || (a.deadline || "9999").localeCompare(b.deadline || "9999"));
  state.shown = rows;
  state.limit = PAGE_SIZE;
  draw();
}
function draw() {
  const list = $("list");
  list.replaceChildren(...state.shown.slice(0, state.limit).map(card));
  $("empty").hidden = state.shown.length !== 0 || state.all.length === 0;
  $("more").hidden = state.shown.length <= state.limit;
  $("shown").textContent = `Showing ${Math.min(state.limit, state.shown.length)} of ${state.shown.length} matching (${state.all.length} total)`;
}

function fillSelect(id, values) {
  const s = $(id);
  for (const v of values) { const o = el("option", "", v); o.value = v; s.append(o); }
}

async function load() {
  const sub = issueUrl("submit-position.yml", {});
  if (sub) $("submit-link").href = sub; else $("submit-link").parentElement.remove();
  if (!REPO.includes("OWNER")) $("repo-link").href = `https://github.com/${REPO}`; else $("repo-link").remove();
  try {
    const res = await fetch(`data/listings.json?v=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const today = todayISO();
    state.all = (Array.isArray(data.listings) ? data.listings : []).filter((x) => !x.deadline || x.deadline >= today);
    const fieldsInUse = new Set(state.all.map((x) => x.field));
    fillSelect("field", (data.fields || [...fieldsInUse]).filter((f) => fieldsInUse.has(f)));
    fillSelect("state", [...new Set(state.all.map((x) => x.state).filter(Boolean))].sort());
    $("stat-count").textContent = state.all.length.toLocaleString();
    $("stat-new").textContent = state.all.filter((x) => x.first_seen >= weekAgo()).length.toLocaleString();
    $("stat-intl").textContent = state.all.filter((x) => x.international === "Open to international applicants").length.toLocaleString();
    $("updated").textContent = data.last_updated ? `Last updated ${data.last_updated}` : "";
    if (!state.all.length) {
      $("notice").hidden = false;
      $("notice").textContent = "The first automatic update has not finished yet. Please check back soon.";
    }
    restoreFromUrl();
    update();
  } catch (err) {
    console.error(err);
    $("notice").hidden = false;
    $("notice").textContent = "Sorry, the listings could not be loaded right now. Please try again later.";
  }
}

for (const id of FILTERS) $(id).addEventListener(id === "q" ? "input" : "change", update);
$("more").addEventListener("click", () => { state.limit += PAGE_SIZE; draw(); });
$("reset").addEventListener("click", () => {
  for (const id of FILTERS) { const n = $(id); if (n.type === "checkbox") n.checked = false; else n.value = id === "sort" ? "new" : ""; }
  update();
});
load();
