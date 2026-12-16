import { api } from "../../shared/api.js";
import { element } from "../../shared/dom.js";
import { collectionJob } from "../../shared/job.js";
import { publicLink } from "../../shared/public-link.js";
import { renderObservation } from "./view.js";
import { mountFilings } from "./filings.js";
import { observationHistory } from "./history.js";

const endpoint = "/api/observations/";
const defaultSources = new Set(["official", "news", "weibo"]);
const filterLabels = { size: "全部体量", industry: "全部行业", ownership: "全部性质" };

function dateString(day) {
  return [day.getFullYear(), day.getMonth() + 1, day.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}

function options(select, values) {
  const saved = select.value;
  select.replaceChildren(new Option(filterLabels[select.name], ""));
  for (const value of [...new Set(values)].sort((a, b) => a.localeCompare(b, "zh-CN"))) {
    select.add(new Option(value, value));
  }
  if (values.includes(saved)) select.value = saved;
}

function setMessage(node, text, error = false) {
  node.textContent = text;
  node.classList.toggle("is-error", error);
}

function mountPage(root, mode, refreshCatalog) {
  renderObservation(root, mode);
  const funds = mode === "funds";
  const form = root.querySelector("[data-observe]");
  const submit = form.querySelector("[type=submit]");
  const stop = form.querySelector("[data-stop]");
  const status = form.querySelector("[data-run-status]");
  const selected = new Set();
  const filings = funds ? mountFilings(form,updateAction) : null;
  let organizations = [];
  let loading = true;
  let running = false;
  const job = collectionJob(endpoint + mode, ({ state }) => {
    running = state === "running" || state === "stopping";
    stop.disabled = state !== "running";
    updateAction();
    form.setAttribute("aria-busy", String(running));
    if (state === "running") setMessage(status, funds ? "正在读取所选栏目、公告和详情…" : "正在找候选人员并读取公开索引…");
    if (state === "stopping") setMessage(status, "正在停止，等待当前请求结束…");
    if (state === "stopped") setMessage(status, "已停止采集");
  });
  stop.addEventListener("click", async () => {
    stop.disabled = true;
    try {
      await job.stop();
    } catch (error) {
      stop.disabled = !running;
      setMessage(status, "停止失败，" + error.message, true);
    }
  });

  function chooseRange(days) {
    const end = new Date();
    const start = new Date(end);
    start.setDate(end.getDate() - days + 1);
    form.elements.start.value = dateString(start);
    form.elements.end.value = dateString(end);
    for (const button of form.querySelectorAll("[data-range]")) {
      button.setAttribute("aria-pressed", String(Number(button.dataset.range) === days));
    }
  }

  function visibleUnits() {
    return organizations.filter((row) => [...form.querySelectorAll("[data-filter]")]
      .every((filter) => !filter.value || row[filter.name] === filter.value));
  }

  function updateAction() {
    if (funds) {
      const visible = visibleUnits();
      const checked = visible.filter((unit) => selected.has(unit.id)).length;
      form.querySelector("[data-catalog-count]").textContent = `已选 ${checked} / ${visible.length} 家`;
      form.querySelector("[data-select-visible]").disabled = loading || !visible.length;
      form.querySelector("[data-clear]").disabled = !selected.size;
      const hasFilings = filings.codes().length > 0;
      submit.disabled = running || loading || (!hasFilings && checked === 0) || checked > 12;
      submit.textContent = !hasFilings ? "采集官网内容" : checked ? "采集官网与公告" : "采集公告";
    } else {
      submit.disabled = running || loading || !form.querySelector('[name="platform"]:checked');
    }
  }

  function drawDirectory() {
    const list = form.querySelector("[data-directory]");
    const units = visibleUnits();
    list.replaceChildren();
    if (!units.length) list.append(element("p", "没有符合筛选的单位，可调整条件或添加单位。", "empty"));
    for (const unit of units) {
      const row = element("div", "", "directory-row");
      const label = element("label");
      const checked = element("input");
      Object.assign(checked, { type: "checkbox", name: "unit", value: unit.id, checked: selected.has(unit.id) });
      const body = element("span");
      body.append(element("strong", unit.name), element("small", [unit.size, unit.industry, unit.ownership].join(" · "), "muted"));
      label.append(checked, body);
      row.append(label);
      const link = publicLink(unit.news_url, "官网 ↗");
      if (link) row.append(link);
      list.append(row);
    }
    updateAction();
  }

  function catalog(data) {
    organizations = data.organizations;
    if (funds) {
      for (const filter of form.querySelectorAll("[data-filter]")) options(filter, organizations.map((row) => row[filter.name]));
      loading = false;
      drawDirectory();
    } else {
      options(form.elements.industry, organizations.map((row) => row.industry));
      const platforms = form.querySelector("[data-platforms]");
      const checked = new Set(loading ? defaultSources : new FormData(form).getAll("platform"));
      platforms.replaceChildren();
      for (const source of data.platforms) {
        const label = element("label", "", "source-checkbox");
        const input = element("input");
        Object.assign(input, { type: "checkbox", name: "platform", value: source.id, checked: checked.has(source.id) });
        label.append(input, source.label);
        platforms.append(label);
      }
      loading = false;
      updateAction();
    }
  }

  form.addEventListener("change", ({ target }) => {
    if (target.matches("[data-filter]")) drawDirectory();
    if (target.name === "unit") {
      if (target.checked) selected.add(target.value);
      else selected.delete(target.value);
    }
    if (["start", "end"].includes(target.name)) {
      for (const button of form.querySelectorAll("[data-range]")) button.setAttribute("aria-pressed", "false");
    }
    updateAction();
  });

  form.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (button?.dataset.range) chooseRange(Number(button.dataset.range));
    if (button?.matches("[data-select-visible]")) {
      for (const unit of visibleUnits().slice(0, 12)) selected.add(unit.id);
      drawDirectory();
    }
    if (button?.matches("[data-clear]")) {
      selected.clear();
      drawDirectory();
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    const fields = new FormData(form);
    const start = fields.get("start");
    const end = fields.get("end");
    if (start > end) return setMessage(status, "起始日期不能晚于结束日期", true);
    const body = funds
      ? { start, end, ...filings.query(), organizations: visibleUnits().filter((unit) => selected.has(unit.id)).map((unit) => unit.id), signals_only: fields.has("signals_only") }
      : { start, end, industry: fields.get("industry"), company: fields.get("company").trim(), name: fields.get("name").trim(),
          leader_url: fields.get("leader_url").trim(), platforms: fields.getAll("platform"), prune_namesakes: fields.has("prune_namesakes") };
    if (!funds && !body.industry && !body.company && !body.name) return setMessage(status, "请选择行业，或填写公司名称、人员姓名关键词。", true);
    running = true;
    updateAction();
    form.setAttribute("aria-busy", "true");
    setMessage(status, funds ? "正在读取所选栏目、公告和详情…" : "正在找候选人员并读取公开索引…");
    try {
      const result = await job.run(body);
      if (result) {
        history.completed(result);
        setMessage(status, `本次完成，采集 ${result.items.length} 条，剪枝 ${result.pruned_count} 条。`);
      }
    } catch (error) {
      setMessage(status, "采集失败，" + error.message, true);
    } finally {
      running = false;
      updateAction();
      form.removeAttribute("aria-busy");
    }
  });

  const unitForm = root.querySelector("[data-unit]");
  unitForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = unitForm.querySelector("button");
    const message = unitForm.querySelector("[role=status]");
    button.disabled = true;
    try {
      const unit = await api(endpoint + "catalog", { method: "POST", body: Object.fromEntries(new FormData(unitForm)) });
      await refreshCatalog();
      unitForm.reset();
      setMessage(message, "已保存 " + unit.name);
    } catch (error) {
      setMessage(message, "保存失败，" + error.message, true);
    } finally {
      button.disabled = false;
    }
  });

  chooseRange(30);
  const history = observationHistory(root, endpoint + mode, (query) => {
    if (loading || running) {
      setMessage(status, "请在当前任务结束后复用条件。");
      return;
    }
    for (const key of ["start", "end", "industry", "company", "name", "leader_url"]) {
      const control = form.elements.namedItem(key);
      if (control) control.value = query[key] ?? "";
    }
    for (const button of form.querySelectorAll("[data-range]")) button.setAttribute("aria-pressed", "false");
    let missing = false;
    if (funds) {
      for (const filter of form.querySelectorAll("[data-filter]")) filter.value = "";
      selected.clear();
      for (const id of query.organizations) {
        if (organizations.some((unit) => unit.id === id)) selected.add(id);
        else missing = true;
      }
      form.elements.signals_only.checked = query.signals_only;
      filings.restore(query);
      drawDirectory();
    } else {
      for (const field of form.querySelectorAll("[name=platform]")) field.checked = query.platforms.includes(field.value);
      form.elements.prune_namesakes.checked = query.prune_namesakes;
      updateAction();
    }
    setMessage(status, missing ? "部分单位已移出目录，请检查勾选项。" : "已填入历史条件，可调整日期后再次采集。", missing);
    form.scrollIntoView({ block: "start" });
  });
  job.resume().then(history.completed).catch((error) => setMessage(status, error.message, true));
  return { catalog, handleError: (error) => setMessage(status, "读取目录失败，" + error.message, true) };
}

export function mountObservations() {
  async function refreshCatalog() {
    const data = await api(endpoint + "catalog");
    for (const page of pages) page.catalog(data);
  }
  const pages = ["funds", "people"].map((mode) => mountPage(document.querySelector(`#${mode}-page`), mode, refreshCatalog));
  refreshCatalog().catch((error) => pages.forEach((page) => page.handleError(error)));
}
