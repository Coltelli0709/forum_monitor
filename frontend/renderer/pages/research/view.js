import { element } from "../../shared/dom.js";
import { publicLink } from "../../shared/public-link.js";

export function renderPage(root) {
  root.innerHTML = `
    <section class="card research-watch">
      <div class="card-head"><h2>观察清单</h2><span class="tag" data-size></span></div>
      <p class="hint">名称和别名任一命中即可。填入股票代码后，可把统计结果传给选股模拟器。</p>
      <div data-watches></div>
      <form data-editor>
        <div class="form-grid">
          <label>公司或产品名<input name="name" type="text" minlength="2" maxlength="48" placeholder="例如 比亚迪" required></label>
          <label>股票代码（可选）<input name="symbol" type="text" placeholder="002594.SZ" maxlength="9"></label>
          <label class="full">别名或产品词<input name="aliases" type="text" placeholder="仰望 U8，腾势 D9"></label>
          <label class="full">排除词<input name="exclude" type="text" placeholder="多个词用逗号分开，每个至少两个字"></label>
        </div>
        <div class="row gap">
          <button class="btn primary" data-add disabled>添加并保存</button>
          <button class="btn ghost" type="reset" data-reset hidden>取消编辑</button>
        </div>
        <p class="muted" data-edit-msg role="status"></p>
      </form>
    </section>
    <section class="card research-query">
      <div class="card-head"><h2>统计范围</h2><span class="tag">仅本地</span></div>
      <form data-options>
        <div class="form-grid">
          <label>截止日<input type="date" name="end" min="2000-01-01" required></label>
          <label>统计周期<select name="days">
            <option value="1">1 天</option><option value="7" selected>7 天</option>
            <option value="14">14 天</option><option value="30">30 天</option><option value="90">90 天</option>
          </select></label>
        </div>
        <fieldset><legend>数据来源</legend><div data-channels></div></fieldset>
        <label class="row gap"><input type="checkbox" name="ocr" checked>计入图片识别文字</label>
        <p class="hint">按采集日期比较前后两个等长周期，自动排除本地示例与剪枝内容。每层回复须独立命中。</p>
        <div class="row gap"><button class="btn primary" data-run disabled>分析本地数据</button>
          <button class="btn danger" type="button" data-stop disabled>停止</button>
        </div>
      </form>
      <p class="muted" role="status" data-analysis-msg></p>
      <details><summary>统计口径</summary>
        <p class="hint">按楼层与资讯条目计数。相同观察模式下重复抓取的同一链接只取首次。合并时忽略大小写、常见标点、链接与空格，按本期首次出现日期绘图。不同对象可能命中同一条内容。</p>
        <p class="hint">社区语气和事件类型由命中附近的词语标注，无法稳定识别反讽和歧义。请查看来源核实。缺少样本的日期显示为零。</p>
      </details>
    </section>
    <section class="card span-2 research-results" hidden>
      <div class="card-head"><h2>热度对照</h2>
        <div class="row gap"><button type="button" class="btn ghost" data-copy hidden>复制选股 JSON</button>
        <button class="btn primary" type="button" data-export>导出报告与 JSON</button></div></div>
      <p data-dates class="muted"></p><p data-coverage class="muted"></p>
      <p role="status" data-export-msg class="muted"></p>
      <div data-ranking></div><div data-detail></div>
    </section>`;
}

function dayAt(start, index) {
  const d = new Date(start + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + index);
  return d.toISOString().slice(0, 10);
}

function trend(row, start, chooseDay) {
  const chart = element("div", "", "heat-chart");
  const peak = Math.max(0,...row.trend);
  const max = Math.max(1,peak);
  const caption = element("p", "每日去重数 · 点击柱形筛选证据", "muted");
  const bars = element("div", "", "heat-bars");
  bars.setAttribute("aria-label", "每日去重内容数");
  row.trend.forEach((count, i) => {
    const date = dayAt(start, i);
    const button = element("button");
    button.title = date + " · " + count + " 条";
    button.setAttribute("aria-label", button.title);
    const bar = element("span");
    bar.style.height = Math.max(count ? 6 : 2, 100 * count / max) + "%";
    if (!count) bar.className = "zero";
    button.append(bar);
    button.onmouseenter = button.onfocus = () => { caption.textContent = button.title; };
    button.onclick = () => {
      const selected = button.getAttribute("aria-pressed") === "true";
      for (const other of bars.children) other.setAttribute("aria-pressed", "false");
      button.setAttribute("aria-pressed", String(!selected));
      chooseDay(selected ? "" : date);
    };
    bars.append(button);
  });
  const axis = element("div", "", "heat-axis muted");
  axis.append(element("span", start), element("span", "峰值 " + peak + " 条"),
    element("span", dayAt(start, row.trend.length - 1)));
  chart.append(caption, bars, axis);
  return chart;
}

const tones = { positive:"正向词", negative:"负向词", mixed:"混合", neutral:"未标注", official:"资讯" };

function evidenceCard(item, labels) {
  const card = element("article", "", "evidence");
  const header = element("div", "", "row gap");
  header.append(element("span", [item.day, labels[item.channel], item.origin].join(" · "), "muted"));
  for (const tag of [tones[item.tone], ...item.tags]) header.append(element("span", tag, "tag"));
  if (item.copies > 1) header.append(element("span", "相同文案 × " + item.copies, "tag copies"));
  card.append(header, element("h3", item.title), element("p", item.snippet));
  const footer = element("div", "", "row gap muted");
  footer.append(element("span", item.via + "命中「" + item.word + "」"));
  const link = publicLink(item.url, "查看原文 ↗");
  if (link) footer.append(link);
  card.append(footer);
  return card;
}

function detail(target, row, result) {
  const metrics = row.metrics;
  const intro = element("div", "", "research-detail");
  const evidence = element("div", "", "evidence-list");
  const filter = element("select");
  filter.setAttribute("aria-label", "筛选证据");
  for (const [key, label] of [["all","全部证据"],["copies","重复文案"],...Object.entries(tones),
    ...["产品进展","资金意向","人员变动"].map(key => [key,key])]) filter.add(new Option(label,key));
  const count = element("p", "", "muted");
  let day = "";
  function update() {
    const hits = row.evidence.filter(item => (!day || day === item.day) && (filter.value === "all" ||
      filter.value === item.tone || item.tags.includes(filter.value) || (filter.value === "copies" && item.copies > 1)));
    count.textContent = (day ? day + " · 再点该日期取消 · " : "") + "显示 " + hits.length + " 条" +
      (metrics.unique > 100 ? " · 仅从最近 100 条筛选" : "");
    evidence.replaceChildren(...hits.map(item => evidenceCard(item,result.channels)));
    if (!hits.length) evidence.append(element("p", "所选条件没有匹配证据", "empty"));
  }
  filter.onchange = update;
  const breakdown = element("div", "", "research-metrics");
  const stats = [["命中",metrics.mentions],["合并重复", metrics.mentions - metrics.unique],
    ["排除",row.excluded],["活跃天数",metrics.active_days],["正向词",metrics.positive],
    ["负向词",metrics.negative],["混合",metrics.mixed],["资讯",metrics.official]];
  for (const [key,value] of stats) {
    const cell = element("div");
    cell.append(element("strong",String(value)),element("span",key,"muted"));
    breakdown.append(cell);
  }
  const channels = Object.entries(row.sources).map(([key,value]) => result.channels[key]+" "+value);
  const left = element("div");
  left.append(element("h3",row.name+" · 每日去重数"),trend(row,result.start, value => { day=value; update(); }),
    element("p",channels.length ? "命中来源  "+channels.join(" · ") : "本期未命中，可调整关键词或日期","muted"));
  intro.append(left,breakdown);
  const tools = element("div","","row gap research-tools");
  tools.append(element("h3","原文证据"),filter,count);
  target.replaceChildren(intro,tools,evidence);
  update();
}

export function renderResults(root, result) {
  root.hidden = false;
  const counts = result.counts;
  root.querySelector("[data-dates]").textContent = result.start+" 至 "+result.end+"   /   对照 "+result.previous_start+" 至 "+result.previous_end;
  root.querySelector("[data-coverage]").textContent = "两期共检查 "+(counts.floors||0)+" 层、"+(counts.articles||0)+" 篇资讯 · "+
    (counts.markdown||0)+" 篇从 Markdown 恢复 · "+(counts.legacy||0)+" 层使用整帖时间 · "+(counts.unavailable||0)+" 份资料无法读取";
  const table = element("table");
  const tr = table.createTHead().insertRow();
  for (const label of ["观察对象","去重","上期","增减","产品","资金","人事"]) tr.append(element("th",label));
  const body = table.createTBody();
  for (const row of result.rows) {
    const line = body.insertRow();
    const item = element("button", row.name);
    if (row.symbol) item.append(element("small",row.symbol,"muted"));
    line.insertCell().append(item);
    for (const key of ["unique","previous","change","products","capital","personnel"]) {
      const value = row.metrics[key];
      line.insertCell().textContent = (key === "change" && value>0 ? "+" : "") + value;
    }
    line.onclick = () => {
      for (const other of body.querySelectorAll("button")) other.setAttribute("aria-pressed",String(other === item));
      detail(root.querySelector("[data-detail]"),row,result);
    };
  }
  root.querySelector("[data-ranking]").replaceChildren(table);
  body.rows[0]?.click();
}
