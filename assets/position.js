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
})();
