// Visitor counter shared with nareshkhanal.com.np (see /visitors/): one tiny request per page.
// The counter counts a browser once per 30 minutes, stores only the approximate place, and uses no cookies.
// "Don't count my own visits" on the visitors page also works here (same website).
(() => {
  const API = "https://visitors.khanal-nishani53.workers.dev/hit";
  try { if (localStorage.getItem("visitors-ignore") === "1") return; } catch (e) {}
  try {
    if (!(navigator.sendBeacon && navigator.sendBeacon(API, ""))) {
      fetch(API, { method: "POST", body: "", keepalive: true, mode: "no-cors" });
    }
  } catch (e) {}
})();

// Shared helpers for the list page and the position pages. Plain JavaScript, no build step.
(() => {
  const KEY = "gau:saved";
  const DAY = 86400000;
  const todayISO = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };
  const daysUntil = (iso) => Math.round((new Date(iso + "T12:00:00") - new Date(todayISO() + "T12:00:00")) / DAY);

  // Saved positions live in this browser only (no account, nothing sent anywhere).
  const saved = {
    all() {
      try { const v = JSON.parse(localStorage.getItem(KEY) || "[]"); return Array.isArray(v) ? v : []; }
      catch { return []; }
    },
    has(id) { return saved.all().includes(id); },
    toggle(id) {
      const list = saved.all();
      const i = list.indexOf(id);
      if (i >= 0) list.splice(i, 1); else list.unshift(id);
      try { localStorage.setItem(KEY, JSON.stringify(list.slice(0, 300))); } catch { /* private mode: ignore */ }
      document.dispatchEvent(new CustomEvent("saved-change"));
      return i < 0;
    },
  };

  let toastTimer;
  function toast(msg) {
    let t = document.getElementById("toast");
    if (!t) { t = document.createElement("div"); t.id = "toast"; t.className = "toast"; t.setAttribute("role", "status"); document.body.append(t); }
    t.textContent = msg;
    t.classList.add("on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("on"), 2400);
  }

  // A calendar file (.ics) with the deadline as an all-day event and a reminder a week before.
  function calendar({ id, title, date, url, university }) {
    const d = date.replace(/-/g, "");
    const next = new Date(date + "T12:00:00"); next.setDate(next.getDate() + 1);
    const d2 = `${next.getFullYear()}${String(next.getMonth() + 1).padStart(2, "0")}${String(next.getDate()).padStart(2, "0")}`;
    const clean = (s) => String(s || "").replace(/[\\;,]/g, (m) => "\\" + m).replace(/\n/g, " ");
    const lines = [
      "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Grad Assistantships USA//EN", "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
      `UID:${id || d}-deadline@grad-assistantships-usa`, `DTSTAMP:${new Date().toISOString().replace(/[-:]/g, "").slice(0, 15)}Z`,
      `DTSTART;VALUE=DATE:${d}`, `DTEND;VALUE=DATE:${d2}`,
      `SUMMARY:${clean("Application deadline: " + title)}`,
      `DESCRIPTION:${clean((university ? university + ". " : "") + "Details: " + url)}`, `URL:${url}`,
      "BEGIN:VALARM", "TRIGGER:-P7D", "ACTION:DISPLAY", `DESCRIPTION:${clean("One week left: " + title)}`, "END:VALARM",
      "END:VEVENT", "END:VCALENDAR",
    ];
    const blob = new Blob([lines.join("\r\n")], { type: "text/calendar" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `deadline-${id || d}.ics` });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    toast("Calendar file downloaded. Open it to add the deadline.");
  }

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); toast("Link copied"); }
    catch { window.prompt("Copy this link:", text); }
  }

  function updateSavedBadges() {
    const n = saved.all().length;
    document.querySelectorAll("[data-saved-count]").forEach((b) => { b.textContent = n; b.hidden = n === 0; });
  }
  document.addEventListener("saved-change", updateSavedBadges);
  document.addEventListener("DOMContentLoaded", updateSavedBadges);

  window.GAU = { saved, toast, calendar, copy, daysUntil, todayISO, DAY };
})();
