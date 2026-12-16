import { api } from "../../shared/api.js";
import { element } from "../../shared/dom.js";
import { renderPage, renderResults } from "./view.js";

const endpoint = "/api/research";
const terms = value => [...new Set(value.split(/[，,、；;\n]/).map(v => v.trim()).filter(Boolean))];

function localDate() {
  const today = new Date();
  return new Date(today.getTime() - today.getTimezoneOffset()*60000).toISOString().slice(0,10);
}

export function mountResearch(root) {
  renderPage(root);
  const $ = q => root.querySelector(q);
  const editor = $("[data-editor]");
  const form = $("[data-options]");
  const results = $(".research-results");
  const status = $("[data-analysis-msg]");
  const msg = $("[data-edit-msg]");
  const copy = $("[data-copy]");
  const save = $("[data-export]");
  const notice = $("[data-export-msg]");
  const go = $("[data-run]");
  const stop = $("[data-stop]");
  const add = $("[data-add]");
  const list = $("[data-watches]");
  form.elements.end.value = form.elements.end.max = localDate();
  let watches = [];
  let edit = -1;
  let working = false;
  let saving = false;
  let version = 0;
  let ticket = "";
  let strategy = null;

  function clear() {
    version++;
    results.hidden = true;
    ticket = "";
    strategy = null;
    notice.textContent = "";
    status.textContent = "";
    copy.hidden = true;
  }

  function controls() {
    editor.querySelectorAll("input, button").forEach(input => {input.disabled = saving || working;});
    list.querySelectorAll("button").forEach(btn => {btn.disabled = saving || working;});
    form.querySelectorAll("input, select").forEach(input => {input.disabled = working;});
    go.disabled = saving || working || !watches.length;
    stop.disabled = !working;
    go.textContent = working ? "分析中…" : "分析本地数据";
  }

  function showWatches() {
    list.replaceChildren();
    $("[data-size]").textContent = watches.length+" / 50";
    watches.forEach((watch,i) => {
      const row = element("div","","watch-entry");
      const info = element("div");
      info.append(element("strong",watch.name),element("small", [watch.symbol,...watch.aliases].filter(Boolean).join(" · "),"muted"));
      if (watch.exclude.length) info.append(element("small","排除 "+watch.exclude.join("、"),"muted"));
      const change = element("button","编辑","btn ghost");
      const remove = element("button","移除","btn ghost");
      change.onclick = () => {
        edit = i;
        for (const [key,value] of Object.entries(watch)) {
          editor.elements.namedItem(key).value = Array.isArray(value) ? value.join("，") : value;
        }
        editor.elements.namedItem("name").focus();
        add.textContent = "保存更改";
        $("[data-reset]").hidden = false;
        msg.textContent = "";
      };
      remove.onclick = () => {
        if (remove.dataset.confirm === "yes") return persist(watches.filter((_,j) => j !== i));
        remove.dataset.confirm = "yes";
        remove.textContent = "确认移除";
        setTimeout(() => { remove.dataset.confirm = ""; remove.textContent = "移除"; },4000);
      };
      row.append(info, change, remove);
      list.append(row);
    });
  }

  async function persist(next) {
    saving = true;
    controls();
    try {
      const data = await api(endpoint+"/watchlist",{method:"PUT",body:{watches:next}});
      watches = data.watches;
      clear();
      editor.reset();
      showWatches();
      msg.textContent = "已保存到本机";
    } catch (error) { msg.textContent = error.message; }
    finally { saving = false; controls(); }
  }

  editor.onreset = () => {
    edit = -1;
    add.textContent = "添加并保存";
    $("[data-reset]").hidden = true;
    msg.textContent = "";
  };
  editor.onsubmit = event => {
    event.preventDefault();
    const fields = new FormData(editor);
    const row = { name:fields.get("name").trim(), symbol:fields.get("symbol").trim().toUpperCase(),
      aliases:terms(fields.get("aliases")), exclude:terms(fields.get("exclude")) };
    if (row.symbol && !/^(?:6\d{5}\.SH|[03]\d{5}\.SZ|(?:[48]\d{5}|920\d{3})\.BJ)$/.test(row.symbol)) {
      msg.textContent = "请输入 6 位代码加 .SH、.SZ 或 .BJ，例如 002594.SZ";
      return;
    }
    if ([row.name,...row.aliases,...row.exclude].some(x => Array.from(x).length < 2 || Array.from(x).length>48)) {
      msg.textContent = "名称、别名和排除词每项 2 至 48 个字";
      return;
    }
    if (watches.some((w,i) => edit !== i && (w.name.toLowerCase() === row.name.toLowerCase() || row.symbol && w.symbol === row.symbol))) {
      msg.textContent = "名称或代码重复，请编辑已有条目并添加别名";
      return;
    }
    if (edit < 0 && watches.length >= 50) {
      msg.textContent = "清单最多保存 50 项";
      return;
    }
    const revised = [...watches];
    revised[edit < 0 ? revised.length : edit] = row;
    persist(revised);
  };

  form.onchange = clear;
  window.addEventListener("monitor-storage-changed",clear);
  form.onsubmit = async event => {
    event.preventDefault();
    if (working || saving || !watches.length) return;
    const fields = new FormData(form);
    const body = {watches, end:fields.get("end"), days:Number(fields.get("days")),
      channels:fields.getAll("channel"), include_ocr:fields.has("ocr")};
    if (!body.channels.length) {
      status.textContent = "至少勾选一个数据来源";
      return;
    }
    clear();
    const snapshot = version;
    working = true;
    controls();
    status.textContent = "正在检查本地楼层和资讯…";
    const start = api(endpoint+"/start",{method:"POST",body});
    stop.onclick = async () => {
      stop.disabled = true;
      try {
        await start;
        await api(endpoint+"/stop",{method:"POST"});
      } catch (error) {status.textContent = error.message;}
    };
    try {
      let state = await start;
      while (["running","stopping"].includes(state.state)) {
        await new Promise(resolve => setTimeout(resolve,300));
        state = await api(endpoint+"/job");
      }
      if (snapshot !== version) return;
      if (state.state !== "done") {
        status.textContent = state.message || "分析已停止";
        return;
      }
      ticket = state.id;
      renderResults(results,state.result);
      save.textContent = watches.some(w => w.symbol) ? "导出报告与 JSON" : "导出 Markdown";
      status.textContent = "分析完成 · "+state.result.rows.length+" 个对象";
      results.scrollIntoView({block:"start",behavior:"smooth"});
    } catch (error) { status.textContent = "分析失败，"+error.message; }
    finally {working = false; controls();}
  };
  save.onclick = async () => {
    const snapshot = version;
    save.disabled = true;
    try {
      const files = await api(endpoint+"/export/"+ticket,{method:"POST"});
      if (snapshot !== version) return;
      strategy = files.strategy;
      notice.textContent = "报告已保存到 "+files.report+(files.file?"\n选股文件已保存到 "+files.file:"\n填入股票代码即可同时导出选股 JSON");
      copy.hidden = !strategy;
    } catch (error) {notice.textContent=error.message;}
    finally {save.disabled=false;}
  };
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(strategy,null,2));
      copy.textContent="已复制";
      setTimeout(() => {copy.textContent="复制选股 JSON";},1800);
    } catch {notice.textContent+="\n无法写入剪贴板，请直接导入已保存的 JSON 文件。";}
  };

  api(endpoint+"/watchlist").then(data => {
    watches = data.watches;
    for (const [key,label] of Object.entries(data.channels)) {
      const node = element("label");
      const input = element("input");
      Object.assign(input,{type:"checkbox",name:"channel",value:key,checked:true});
      node.append(input,label);
      $("[data-channels]").append(node);
    }
    showWatches();
    controls();
  }).catch(error => {msg.textContent=error.message;});
}
