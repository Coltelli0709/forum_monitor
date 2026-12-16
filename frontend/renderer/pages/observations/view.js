import { filingFields } from "./filings.js";
import { publicLink } from "../../shared/public-link.js";
import { element } from "../../shared/dom.js";

function dates() {
  return `<div class="card-head"><h2>日期范围</h2></div>
    <div class="row gap date-presets" aria-label="快速选择日期">
      <button class="btn ghost" type="button" data-range="7">近 7 天</button>
      <button class="btn ghost" type="button" data-range="30">近 30 天</button>
      <button class="btn ghost" type="button" data-range="90">近 90 天</button>
    </div>
    <div class="form-grid observation-dates"><label>从<input type="date" name="start" required /></label><label>到<input type="date" name="end" required /></label></div>`;
}

function fundsForm() {
  return `<section class="card observation-targets">
    <div class="card-head"><h2>单位目录</h2><span class="tag" data-catalog-count>读取中</span></div>
    <div class="form-grid directory-filters">
      <label>体量<select name="size" data-filter></select></label>
      <label>行业<select name="industry" data-filter></select></label>
      <label>性质<select name="ownership" data-filter></select></label>
    </div>
    <div class="row gap directory-select"><button class="btn ghost" type="button" data-select-visible>勾选当前列表</button><button class="btn ghost" type="button" data-clear>清空勾选</button></div>
    <div class="directory" data-directory aria-label="可采集单位"></div>
    <p class="hint">体量使用单位目录的标签。每次最多勾选 12 家；提交时使用当前筛选内的单位。</p>
    ${filingFields()}
  </section>`;
}

function unitForm() {
  return `<details class="card span-2 add-unit">
    <summary>添加或更新单位</summary>
    <form data-unit>
      <p class="hint">填写与目录相同的名称可更新现有单位。官网地址可填新闻、公告或 RSS 栏目。</p>
      <div class="form-grid">
        <label>单位名称<input type="text" name="name" maxlength="80" required /></label>
        <label>体量<input type="text" name="size" maxlength="40" placeholder="例如 大型" required /></label>
        <label>行业<input type="text" name="industry" maxlength="50" placeholder="例如 银行" required /></label>
        <label>性质<input type="text" name="ownership" maxlength="50" placeholder="例如 国有控股" required /></label>
        <label>官网新闻或公告栏目<input type="url" name="news_url" maxlength="1000" required /></label>
        <label>官网管理层页面（可选）<input type="url" name="leaders_url" maxlength="1000" /></label>
      </div>
      <div class="row gap"><button class="btn primary" type="submit">保存单位</button><span class="muted" role="status"></span></div>
    </form>
  </details>`;
}

function peopleForm() {
  return `<section class="card observation-targets">
    <div class="card-head"><h2>调查线索</h2></div>
    <div class="form-grid">
      <label class="full">行业<select name="industry" data-industry></select></label>
      <label>公司名称<input type="text" name="company" maxlength="100" placeholder="例如 工商银行" /></label>
      <label>人员姓名关键词<input type="text" name="name" maxlength="60" placeholder="可用姓名的一部分筛选候选" /></label>
      <label class="full">公开管理层页面（可选）<input type="url" name="leader_url" maxlength="1000" placeholder="https://…" /></label>
    </div>
    <fieldset class="observation-sources"><legend>资讯平台</legend><div class="row gap" data-platforms></div></fieldset>
    <p class="hint">先查官网管理层和公开报道线索，再查所选平台可被公开索引的内容。</p>
  </section>`;
}

export function renderObservation(root, mode) {
  const funds = mode === "funds";
  root.innerHTML = `
    <form class="observation-form span-2" data-observe>
      ${funds ? fundsForm() : peopleForm()}
      <section class="card observation-period">
        ${dates()}
        <label class="row gap observation-toggle"><input type="checkbox" name="${funds ? "signals_only" : "prune_namesakes"}" ${funds ? "" : "checked"} /> ${funds ? "只保留含资金意向词的内容" : "剪枝疑似同名和单位不符的资讯"}</label>
        <p class="hint">${funds ? "意向词包括投资、融资、采购、合作等。结果会标出命中类别。" : "会检查人名附近是否出现其他工作室或公司，并保留剪枝记录供复核。"}</p>
        <div class="row gap"><button class="btn primary" type="submit" disabled>${funds ? "采集官网内容" : "开始人员观察"}</button>
        <button class="btn danger" type="button" data-stop disabled>停止</button></div>
        <p class="muted observation-status" role="status" data-run-status></p>
      </section>
    </form>
    ${funds ? unitForm() : `<section class="card span-2" data-candidates hidden><div class="card-head"><h2>人员候选</h2></div><div class="candidate-grid" data-person-list></div></section>`}
    <section class="card span-2 observation-results" aria-label="采集结果">
      <div class="card-head"><h2>观察记录</h2><a href="#pruned" class="btn ghost" data-pruned-mode="${mode}">剪枝记录</a></div>
      <div class="observation-history">
        <select aria-label="历史记录（最近 50 次）" data-history disabled></select>
        <button type="button" class="btn ghost" data-restore-query disabled>复用条件</button>
      </div>
      <p data-history-notice role="status" class="is-error"></p>
      <div data-results><p class="empty">选好条件后开始采集。</p></div>
    </section>`;
}

function statusCard(source) {
  const row = element("li");
  row.append(element("strong", source.name), element("span", source.message, "muted"));
  const label = { error: "读取失败", partial: "部分失败", empty: "无结果", ok: `${source.count ?? 0} 条` };
  row.append(element("span", label[source.status], `tag source-${source.status}`));
  return row;
}

function articleCard(article) {
  const row = element("article", "", "observation-entry");
  if (article.change) row.append(element("span", article.change === "new" ? "本次多出" : "正文有变化", "tag source-ok"));
  row.append(element("p", [article.source, article.published, article.person, article.company].filter(Boolean).join(" · "), "muted"));
  row.append(element("h3", article.title));
  if (article.tags?.length) {
    const tags = element("div", "", "row gap entry-tags");
    for (const tag of article.tags) tags.append(element("span", tag, "tag"));
    row.append(tags);
  }
  if (article.content) {
    const details = element("details");
    details.append(element("summary", "查看已采内容"), element("p", article.content, "observation-text"));
    row.append(details);
  }
  const origin = publicLink(article.url, "打开来源 ↗");
  if (origin) row.append(origin);
  return row;
}

export function renderResult(root, result) {
  const results = root.querySelector("[data-results]");
  if (!result) {
    results.replaceChildren(element("p", "选好条件后开始采集。", "empty"));
    const candidates = root.querySelector("[data-candidates]");
    if (candidates) candidates.hidden = true;
    return;
  }
  const stats = element("div", "", "observation-summary");
  for (const [label, value] of [["已采集", result.items.length], ["已剪枝", result.pruned_count],
    ["来源失败", result.sources.filter((row) => ["error", "partial"].includes(row.status)).length]]) {
    const cell = element("div");
    cell.append(element("strong", String(value)), element("span", label, "muted"));
    stats.append(cell);
  }
  const meta = element("p", `发布范围 ${result.query.start} 至 ${result.query.end} · 完成于 ${(result.completed_at || "").replace("T", " ")}`, "muted");
  const content = element("div", "", "observation-list");
  if (result.items.length) content.append(...result.items.map(articleCard));
  else content.append(element("p", "这个日期范围暂无已采集内容。可查看来源状态。", "empty"));
  const sources = element("details", "", "observation-source-list");
  sources.open = !result.items.length || result.sources.some(row => ["partial","error"].includes(row.status));
  sources.append(element("summary", `查看来源状态（${result.sources.length}）`));
  const list = element("ul");
  list.append(...result.sources.map(statusCard));
  sources.append(list);
  results.replaceChildren(stats, meta, sources, content, element("p", `已保存到 ${result.path}`, "muted observation-path"));
  if (result.notice) meta.after(element("p", result.notice, "is-error"));
  const baseline = result.comparison;
  if (baseline) {
    const line = element("div", "", "observation-compare");
    const info = "与相同条件的上次记录（" + baseline.start + " 至 " + baseline.end
      + "）相比，多出 " + baseline.new + " 条，正文变化 " + baseline.changed + " 条。日期和来源可见性会影响对比。";
    const check = element("input");
    check.type = "checkbox";
    const label = element("label", "", "row gap");
    label.append(check, "只看差异");
    line.append(element("span", info, "muted"), label);
    sources.before(line);
    const empty = element("p", "两次结果中没有新增或正文变化的条目。", "empty");
    empty.hidden = true;
    content.after(empty);
    check.addEventListener("change", () => {
      Array.from(content.children).forEach((card, i) => {
        card.hidden = check.checked && !result.items[i]?.change;
      });
      empty.hidden = !check.checked || baseline.new + baseline.changed > 0;
    });
  }
  const candidates = root.querySelector("[data-candidates]");
  if (candidates) {
    candidates.hidden = false;
    const people = candidates.querySelector("[data-person-list]");
    people.replaceChildren();
    if (!result.people.length) people.append(element("p", "未提取到候选人员。", "muted"));
    for (const person of result.people) {
      const row = element("article", "", "observation-entry");
      row.append(element("h3", person.name), element("p", [person.company, person.role].filter(Boolean).join(" · "), "muted"));
      row.append(publicLink(person.url, person.evidence + " ↗") || element("p", person.evidence, "muted"));
      people.append(row);
    }
  }
}
