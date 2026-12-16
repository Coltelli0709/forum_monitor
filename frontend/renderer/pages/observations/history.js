import { api } from "../../shared/api.js";
import { mountSchedule } from "./schedule.js";
import { renderResult } from "./view.js";

export function observationHistory(root, endpoint, restore) {
  const select = root.querySelector("[data-history]");
  const reuse = root.querySelector("[data-restore-query]");
  const notice = root.querySelector("[data-history-notice]");
  let current = null;
  let request = 0;

  function show(result) {
    current = result;
    reuse.disabled = !result;
    renderResult(root, result);
  }

  async function refresh(reloadList = true, completed = null, keepId = "") {
    const ticket = ++request;
    notice.textContent = "";
    reuse.disabled = true;
    select.disabled = true;
    try {
      if (reloadList) {
        const { runs } = await api(endpoint + "/history");
        if (request !== ticket) return;
        select.replaceChildren();
        for (const run of runs) {
          const time = run.completed_at.replace("T", " ").slice(0, 19);
          select.add(new Option([time, run.label, run.count + " 条"].join(" · "), run.id));
        }
        if (runs.some(run => run.id === keepId)) select.value = keepId;
        if (!runs.length) select.add(new Option("暂无历史记录", ""));
      }
      const id = select.value;
      const result = !id ? null : completed?.id === id ? completed
        : (await api(endpoint + "/history/" + encodeURIComponent(id))).result;
      if (request === ticket) show(result);
    } catch (error) {
      if (request !== ticket) return;
      show(completed);
      notice.textContent = "读取历史记录失败，" + error.message;
    } finally {
      if (request === ticket) select.disabled = !select.value;
    }
  }

  select.addEventListener("change", () => refresh(false));
  reuse.addEventListener("click", () => {
    if (current) restore(current.query);
  });
  window.addEventListener("monitor-storage-changed", () => {
    select.replaceChildren();
    show(null);
    refresh();
  });
  mountSchedule(root,endpoint,() => {
    const old = select.selectedIndex > 0 ? select.value : "";
    refresh(true, null, old);
  });
  refresh();
  return { completed: (result) => result && refresh(true, result) };
}
