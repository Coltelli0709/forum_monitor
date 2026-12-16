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
  if (row.key) {
    const action = element("button","","btn ghost");
    const note = element("span","","muted");
    const area = element("div","","row gap prune-review");
    function paint() {
      action.textContent = row.keep ? "取消保留" : "下次保留";
      action.setAttribute("aria-pressed", String(!!row.keep));
      note.textContent = row.keep ? "下次在扫描范围内遇到这帖时，将跳过关键词剪枝" : "";
    }
    paint();
    action.onclick = async () => {
      action.disabled = true;
      try {
        const data = await api("/api/pruned/topics/"+row.source+"/"+row.key+"?keep="+!row.keep,{method:"PUT"});
        row.keep = data.keep;
        paint();
      } catch (error) {note.textContent = error.message;}
      finally {action.disabled = false;}
    };
    area.append(action,note);
    card.append(area);
  }
  return card;
}

export function mountPruned(root) {
  root.innerHTML = `<section class="card span-2">
    <form class="row gap archive-controls">
      <label>筛选模式<select aria-label="筛选模式"></select></label>
      <label>搜索剪枝内容<input type="text" placeholder="标题、链接、原因或已取得的正文" maxlength="100"></label>
      <label class="keep-check"><input type="checkbox">只看已标记保留</label>
      <button type="submit" class="btn primary">查询</button>
      <button type="reset" class="btn ghost">重置</button>
    </form>
    <div class="row gap prune-pager">
      <span class="tag" data-count></span>
      <button class="btn ghost" type="button" data-back>上一页</button>
      <button class="btn ghost" type="button" data-forward>下一页</button>
      <button class="btn ghost" type="button" data-refresh>刷新</button>
    </div>
    <div class="observation-list" aria-live="polite"></div></section>`;
  const select = root.querySelector("select");
  const list = root.querySelector(".observation-list");
  const count = root.querySelector("[data-count]");
  const back = root.querySelector("[data-back]");
  const forward = root.querySelector("[data-forward]");
  const form = root.querySelector("form");
  const query = form.querySelector("[type=text]");
  const only = form.querySelector("[type=checkbox]");
  let request = 0;
  let offset = 0;
  const limit = 25;
  for (const [id, label] of Object.entries(modes)) select.add(new Option(label, id));

  async function refresh(position = 0) {
    const current = ++request;
    count.textContent = "读取中";
    back.disabled = forward.disabled = true;
    try {
      const params = new URLSearchParams({mode:select.value,offset:position,limit,q:query.value.trim(),only_keep:only.checked});
      const { items, total } = await api("/api/pruned?"+params);
      if (request !== current) return;
      if (position && !items.length) return refresh(0);
      offset = position;
      count.textContent = total ? (offset+1)+"–"+(offset+items.length)+" / "+total : "0 条";
      back.disabled = offset === 0;
      forward.disabled = offset + limit >= total;
      list.replaceChildren(...items.map(entry));
      if (!items.length) list.append(element("p", "没有匹配的剪枝记录。", "empty"));
    } catch (error) {
      if (request !== current) return;
      count.textContent = "读取失败";
      list.replaceChildren(element("p", error.message, "error-box"));
    }
  }
  form.onsubmit = event => {event.preventDefault(); refresh();};
  form.onreset = () => queueMicrotask(() => refresh());
  only.onchange = () => {
    if (only.checked) select.value = "topics";
    refresh();
  };
  back.onclick = () => refresh(Math.max(0,offset-limit));
  forward.onclick = () => refresh(offset+limit);
  root.querySelector("[data-refresh]").onclick = () => refresh(offset);
  select.onchange = () => {only.checked=false;refresh();};
  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-pruned-mode]");
    if (!link && !event.target.closest('#mode-nav a[href="#pruned"]')) return;
    query.value = "";
    only.checked = false;
    select.value = link && Object.hasOwn(modes,link.dataset.prunedMode) ? link.dataset.prunedMode : "all";
    if (location.hash === "#pruned") refresh();
  });
  return refresh;
}
