// Position pages (p/<id>/): days left, save, calendar, share. Needs common.js.
(() => {
  const { saved, toast, calendar, copy, daysUntil } = window.GAU;

  const status = document.querySelector(".status[data-deadline]");
  if (status) {
    const left = daysUntil(status.dataset.deadline);
    const extra = left < 0 ? (left === -1 ? "passed yesterday" : `passed ${-left} days ago`)
      : left === 0 ? "closes today" : left === 1 ? "1 day left" : `${left} days left`;
    status.textContent += ` · ${extra}`;
    status.className = "status status-" + (left < 0 ? "past" : left <= 14 ? "soon" : "open");
  }

  const saveBtn = document.querySelector("[data-save]");
  const paint = () => {
    if (!saveBtn) return;
    const on = saved.has(saveBtn.dataset.save);
    saveBtn.setAttribute("aria-pressed", String(on));
    saveBtn.querySelector("span").textContent = on ? "Saved" : "Save";
  };
  if (saveBtn) {
    paint();
    saveBtn.addEventListener("click", () => {
      const on = saved.toggle(saveBtn.dataset.save);
      paint();
      toast(on ? "Saved. Find it under Saved on the main page." : "Removed from saved");
    });
  }

  const cal = document.querySelector("[data-ics]");
  if (cal) cal.addEventListener("click", () => calendar({
    id: saveBtn ? saveBtn.dataset.save : "", title: cal.dataset.title, date: cal.dataset.date,
    url: cal.dataset.url, university: cal.dataset.uni,
  }));

  const copyBtn = document.querySelector("[data-copy]");
  if (copyBtn) copyBtn.addEventListener("click", () => copy(copyBtn.dataset.copy));
  const native = document.querySelector(".share-native");
  if (native && navigator.share) {
    native.hidden = false;
    native.addEventListener("click", () => navigator.share({ title: document.title, url: copyBtn ? copyBtn.dataset.copy : location.href }).catch(() => {}));
  }

  // "Email the professor": fill in the draft while typing. Name and degree are remembered on this device only.
  const mailer = document.querySelector(".mailer");
  if (mailer) {
    const KEY = "gau-mail", text = mailer.querySelector(".mailer-text"), base = text.textContent;
    const fields = [...mailer.querySelectorAll("[data-fill]")], ticks = [...mailer.querySelectorAll("[data-q]")];
    const mail = mailer.querySelector("[data-mail]"), gmail = mailer.querySelector("[data-gmail]"), cp = mailer.querySelector("[data-mailcopy]");
    let kept = [];
    try { kept = JSON.parse(localStorage.getItem(KEY)) || []; } catch (e) {}
    fields.slice(0, 2).forEach((f, i) => { f.value = typeof kept[i] === "string" ? kept[i] : ""; });
    let body = base;
    const write = () => {
      body = base;
      ticks.forEach((t) => { if (!t.checked) body = body.replace("- " + t.dataset.q + "\n", ""); });
      if (ticks.length && !ticks.some((t) => t.checked)) body = body.replace("May I ask:\n\n", "");
      fields.forEach((f) => { const v = f.value.trim(); if (v) body = body.split(f.dataset.fill).join(v); });
      text.textContent = "";
      body.split(/(\[[^\]]+\])/).forEach((part) => {
        if (fields.some((f) => f.dataset.fill === part)) { const m = document.createElement("mark"); m.textContent = part; text.append(m); } else text.append(part);
      });
      const e = encodeURIComponent, s = e(mailer.dataset.subject), b = e(body.replace(/\n/g, "\r\n")), to = mailer.dataset.to;
      mail.href = `mailto:${to}?subject=${s}&body=${b}`;
      gmail.href = `https://mail.google.com/mail/?view=cm&fs=1&to=${e(to)}&su=${s}&body=${b}`;
      try { localStorage.setItem(KEY, JSON.stringify(fields.slice(0, 2).map((f) => f.value))); } catch (err) {}
    };
    [...fields, ...ticks].forEach((f) => f.addEventListener("input", write));
    gmail.hidden = cp.hidden = false;
    cp.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(body); toast("Email copied. Paste it into your own email."); }
      catch (e) { getSelection().selectAllChildren(text); toast("Selected. Now copy it."); }
    });
    write();
  }
})();
