import { api } from "../../shared/api.js";

export function mountPruningSettings(form) {
  const box = form.elements.minimal;
  const button = form.querySelector("button");
  const status = form.querySelector("[role=status]");
  api("/api/settings").then(({ settings }) => {
    box.checked = settings.filters.pruned_title_link_only === true;
    box.disabled = false;
    button.disabled = false;
  }).catch((error) => { status.textContent = "读取失败，" + error.message; });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    box.disabled = button.disabled = true;
    try {
      await api("/api/settings", { method: "PUT", body: { filters: { pruned_title_link_only: box.checked } } });
      status.textContent = "剪枝设置已保存";
    } catch (error) {
      status.textContent = "保存失败，" + error.message;
    } finally {
      box.disabled = button.disabled = false;
    }
  });
}
