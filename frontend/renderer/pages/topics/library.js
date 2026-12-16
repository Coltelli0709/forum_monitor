import { api } from "../../shared/api.js";
import { element } from "../../shared/dom.js";
import { publicLink } from "../../shared/public-link.js";
import { platformName } from "./sources.js";

const pageSize = 25;
const $ = (id) => document.getElementById(id);

function highlight(parent, text, query) {
  const value = String(text ?? "");
  if (!query) {
    parent.textContent = value;
    return [];
  }
  const pattern = new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
  const fragment = document.createDocumentFragment();
  const marks = [];
  let start = 0;
  for (const match of value.matchAll(pattern)) {
    const mark = element("mark", match[0]);
    fragment.append(value.slice(start, match.index), mark);
    marks.push(mark);
    start = match.index + match[0].length;
    if (marks.length >= 1000) break;
  }
  fragment.append(value.slice(start));
  parent.replaceChildren(fragment);
  return marks;
}

function dateString() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export function mountLibrary() {
  const list = $("thread-list");
  const preview = $("thread-preview");
  const form = $("thread-filters");
  const reader = $("thread-reader");
  let platform = "";
  let request = 0;
  let previewRequest = 0;
  let selection = null;
  let documentPath = "";
  let offset = 0;
  let filters = {};
  let marks = [];
  let matchIndex = 0;
  let loading = false;

  function closeReader() {
    previewRequest++;
    reader.hidden = true;
    selection = null;
    marks = [];
    preview.replaceChildren();
    preview.classList.add("hidden");
    list.querySelector("[aria-pressed=true]")?.setAttribute("aria-pressed", "false");
  }

  function selectMatch(index) {
    if (!marks.length) return;
    marks[matchIndex]?.removeAttribute("data-current");
    matchIndex = (index + marks.length) % marks.length;
    const mark = marks[matchIndex];
    mark.dataset.current = "";
    $("reader-position").textContent = "命中 " + (matchIndex + 1) + " / " + marks.length + (marks.length === 1000 ? "+" : "");
    const delta = mark.getBoundingClientRect().top - preview.getBoundingClientRect().top;
    preview.scrollTop += delta - preview.clientHeight / 3;
  }

  async function openThread(tid, scroll = true) {
    const ticket = ++previewRequest;
    selection = tid;
    reader.hidden = false;
    documentPath = "";
    $("thread-link").replaceChildren();
    $("reader-status").textContent = "读取中…";
    $("reader-find").hidden = true;
    $("copy-markdown").disabled = $("copy-path").disabled = true;
    preview.classList.add("hidden");
    for (const item of list.children) item.setAttribute("aria-pressed", String(item.dataset.tid === String(tid)));
    try {
      const data = await api("/api/data/threads/" + tid + "?platform=" + platform);
      if (ticket !== previewRequest) return;
      documentPath = data.path;
      const link = publicLink(data.url, "查看原帖 ↗");
      if (link) $("thread-link").append(link);
      marks = highlight(preview, data.markdown, filters.q);
      preview.classList.remove("hidden");
      preview.scrollTop = 0;
      $("reader-find").hidden = !marks.length;
      $("copy-markdown").disabled = $("copy-path").disabled = false;
      $("reader-status").textContent = documentPath;
      selectMatch(0);
      if (scroll) reader.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (error) {
      if (ticket === previewRequest) $("reader-status").textContent = error.message;
    }
  }

  function rowButton(row) {
    const item = element("button", "", "thread-item");
    item.type = "button";
    item.dataset.tid = row.tid;
    item.setAttribute("aria-pressed", String(row.tid === selection));
    const title = element("span", "", "thread-title");
    title.title = row.subject || String(row.tid);
    highlight(title, title.title, filters.q);
    const author = row.source_kind === "example" ? "本地示例" : row.author || "未知作者";
    const details = [author, (row.kept_at || "").replace("T", " ").slice(0, 16), (row.posts || 0) + " 层"];
    if (row.images_ocr) details.push("OCR " + row.images_ocr + " 张");
    if (row.added_replies) details.push("上次补入 " + row.added_replies + " 层");
    if (row.missing) details.push("文件缺失");
    const meta = element("span", "", "thread-meta");
    highlight(meta, details.filter(Boolean).join(" · "), filters.q);
    item.append(title, meta);
    if (row.snippet) {
      const snippet = element("span", "", "thread-snippet");
      highlight(snippet, row.snippet, filters.q);
      item.append(snippet);
    }
    item.addEventListener("click", () => openThread(row.tid));
    return item;
  }

  async function load(position = offset, automatic = false) {
    const feedback = $("thread-feedback");
    if (automatic && (offset || filters.q || loading || selection !== null)) {
      feedback.textContent = "采集结果有变化，点击刷新查看";
      return;
    }
    const ticket = ++request;
    const query = new URLSearchParams({ platform, offset: position, limit: pageSize, ...filters });
    feedback.textContent = "正在读取本地索引…";
    loading = true;
    try {
      const data = await api("/api/data/threads?" + query);
      if (ticket !== request) return;
      if (!data.threads.length && position && data.total) {
        return load(Math.floor((data.total - 1) / pageSize) * pageSize);
      }
      offset = position;
      $("data-count").textContent = data.total + " 条";
      const focusId = list.contains(document.activeElement) ? document.activeElement.dataset.tid : null;
      list.replaceChildren(...data.threads.map(rowButton));
      if (!automatic) list.scrollTop = 0;
      if (focusId) list.querySelector('[data-tid="' + focusId + '"]')?.focus({ preventScroll: true });
      if (!data.threads.length) {
        const filtered = filters.q || filters.kind || filters.since || filters.until;
        list.append(element("div", filtered ? "没有符合条件的帖子，请调整筛选" : "暂无已采集帖子", "empty"));
      }
      $("thread-pagination").hidden = data.total <= pageSize;
      $("thread-prev").disabled = !offset;
      $("thread-next").disabled = offset + pageSize >= data.total;
      $("thread-position").textContent = (offset + 1) + "–" + (offset + data.threads.length) + " / " + data.total;
      feedback.textContent = data.unreadable ? data.unreadable + " 个文件不可读，未参与全文匹配" : "";
      if (selection !== null && !automatic) {
        if (data.threads.some(row => row.tid === selection)) openThread(selection, false);
        else closeReader();
      }
    } catch (error) {
      if (ticket === request) feedback.textContent = "读取失败 · " + error.message;
    } finally {
      if (ticket === request) loading = false;
    }
  }

  function apply() {
    const since = $("thread-since").value;
    const until = $("thread-until").value;
    if (since && until && since > until) {
      $("thread-feedback").textContent = "起始日期不能晚于结束日期";
      return;
    }
    const q = $("thread-query").value.trim();
    const kind = $("thread-kind").value;
    filters = {};
    if (q) filters.q = q;
    if (kind !== "all") filters.kind = kind;
    if (since) filters.since = since;
    if (until) filters.until = until;
    closeReader();
    load(0);
  }

  function reset() {
    filters = {};
    closeReader();
    list.replaceChildren();
    $("thread-pagination").hidden = true;
    $("data-count").textContent = "…";
    load(0);
  }

  async function copy(value, label) {
    const ticket = previewRequest;
    try {
      await navigator.clipboard.writeText(value);
      if (ticket === previewRequest) $("reader-status").textContent = label + "已复制 · " + documentPath;
    } catch {
      if (ticket === previewRequest) $("reader-status").textContent = "可手动选择复制 · " + documentPath;
    }
  }

  form.addEventListener("submit", event => { event.preventDefault(); apply(); });
  form.addEventListener("reset", reset);
  $("thread-kind").addEventListener("change", apply);
  $("thread-today").onclick = () => {
    $("thread-since").value = $("thread-until").value = dateString();
    apply();
  };
  $("thread-prev").onclick = () => { closeReader(); load(Math.max(0, offset - pageSize)); };
  $("thread-next").onclick = () => { closeReader(); load(offset + pageSize); };
  $("btn-refresh-data").onclick = () => load();
  $("close-reader").onclick = closeReader;
  $("copy-markdown").onclick = () => copy(preview.textContent, "Markdown");
  $("copy-path").onclick = () => copy(documentPath, "路径");
  $("match-prev").onclick = () => selectMatch(matchIndex - 1);
  $("match-next").onclick = () => selectMatch(matchIndex + 1);
  $("jump-to-data").onclick = event => {
    event.preventDefault();
    $("card-data").scrollIntoView({ behavior: "smooth", block: "start" });
    $("thread-query").focus({ preventScroll: true });
  };
  return {
    select(value) {
      platform = value;
      $("collection-heading").textContent = platformName(value) + " · 已采集内容";
      form.reset();
    },
    changed() { load(0, true); },
    openThread,
  };
}
