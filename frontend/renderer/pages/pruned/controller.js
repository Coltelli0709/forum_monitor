import { api } from "../../shared/api.js";
import { publicLink } from "../../shared/public-link.js";
import { element } from "../../shared/dom.js";

const modes = { all: "所有模式", topics: "监视模式", accounts: "视奸模式", funds: "大型集体资金意向观察", people: "人员观察" };
const sourceNames = { nga: "NGA", tieba: "百度贴吧", xiaohongshu: "小红书", qzone: "QQ 空间" };

function capturedText(payload) {
  if (payload.content) return payload.content;
  if (payload.posts?.length) {
    return payload.posts.map((post) => {
      const images = (post.images || []).map((image) => image.ocr_text || image.url).filter(Boolean);
      return [post.author, post.content, ...images].filter(Boolean).join("\n");
    }).join("\n\n");
  }
  return JSON.stringify(payload, null, 2);
}

function entry(row) {
  const card = element("article", "", "observation-entry");
  const parts = [modes[row.mode], sourceNames[row.source] || row.source, row.recorded_at?.replace("T", " ")];
  card.append(element("p", parts.filter(Boolean).join(" · "), "muted"), element("h3", row.title || "（无标题）"));
  if (row.reason) card.append(element("p", row.reason));
  const link = publicLink(row.url, "打开来源 ↗");
  if (link) card.append(link);
  if (Object.keys(row.captured || {}).length) {
    const detail = element("details");
    detail.append(element("summary", "查看剪枝前已采内容"), element("p", capturedText(row.captured), "observation-text"));
    card.append(detail);
  }
  return card;
}

export function mountPruned(root) {
  root.innerHTML = `<section class="card span-2">
    <div class="row gap archive-controls"><label>筛选模式<select aria-label="筛选模式"></select></label>
    <div class="row gap"><span class="tag" data-count>0 条</span><button class="btn ghost" type="button">刷新</button></div></div>
    <div class="observation-list" aria-live="polite"></div></section>`;
  const select = root.querySelector("select");
  const list = root.querySelector(".observation-list");
  const count = root.querySelector("[data-count]");
  let request = 0;
  for (const [id, label] of Object.entries(modes)) select.add(new Option(label, id));

  async function refresh() {
    const current = ++request;
    count.textContent = "读取中";
    try {
      const { items, total } = await api("/api/pruned?mode=" + select.value);
      if (request !== current) return;
      count.textContent = total > items.length ? `最近 ${items.length} 条 · 共 ${total} 条` : `${total} 条`;
      list.replaceChildren(...items.map(entry));
      if (!items.length) list.append(element("p", "还没有剪枝记录。", "empty"));
    } catch (error) {
      if (request !== current) return;
      count.textContent = "读取失败";
      list.replaceChildren(element("p", error.message, "error-box"));
    }
  }

  root.querySelector("button").addEventListener("click", refresh);
  select.addEventListener("change", refresh);
  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-pruned-mode]");
    if (link && Object.hasOwn(modes, link.dataset.prunedMode)) {
      select.value = link.dataset.prunedMode;
      if (location.hash === "#pruned") refresh();
    } else if (event.target.closest('#mode-nav a[href="#pruned"]')) {
      select.value = "all";
      if (location.hash === "#pruned") refresh();
    }
  });
  return refresh;
}
