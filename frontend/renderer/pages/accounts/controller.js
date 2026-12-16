import { api } from "../../shared/api.js";
import { collectionJob } from "../../shared/job.js";
import { buildReport } from "./report.js";
import { renderAccounts } from "./view.js";
import { moveMember, parseAccountLink, platforms, platformLabel } from "./workflow.js";

function newWorkspace(mode) {
  return {
    mode, autoLogin: false, query: { keyword: "", platforms: platforms.map((item) => item.id), days: 30 }, step: 1, reached: 1,
    url: "", candidates: [], selected: new Set(), profiles: [], profileCache: new Map(), activeProfile: "",
    groups: [], nextGroup: 1, exported: null, exporting: false, message: "", error: false, sources: [], path: "",
  };
}

export function mountAccounts(root) {
  const workspaces = { search: newWorkspace("search"), manual: newWorkspace("manual") };
  let mode = "search";
  let busy = "idle";
  let jobMessage = "";
  const sessions = new Map();
  const current = () => workspaces[mode];
  const active = () => busy === "running" || busy === "stopping";
  const job = collectionJob("/api/accounts", ({ state }) => {
    if (busy === state) return;
    busy = state;
    jobMessage = { running: "正在采集…", stopping: "正在停止，等待当前请求结束…", stopped: "已停止采集" }[state] || "";
    render();
  });

  function render() {
    const state = current();
    const note = document.activeElement?.name === "profile-note" && root.contains(document.activeElement) ? document.activeElement : null;
    const selection = note ? [note.selectionStart, note.selectionEnd] : null;
    const sessionOpen = root.querySelector(".account-sessions")?.open;
    const listScroll = root.querySelector(".candidate-list")?.scrollTop;
    renderAccounts(root, state, mode, state.step === 4 ? buildReport(state) : null, { busy, jobMessage, sessions, sessionOpen });
    const list = root.querySelector(".candidate-list");
    if (list && listScroll) list.scrollTop = listScroll;
    if (selection) {
      const replacement = root.querySelector('[name="profile-note"]');
      replacement?.focus({ preventScroll: true });
      replacement?.setSelectionRange(...selection);
    }
  }

  function notify(state, message, error = false) {
    state.message = message;
    state.error = error;
    if (current() === state) render();
  }

  function go(state, step) {
    state.step = step;
    state.reached = Math.max(state.reached, step);
    notify(state, "");
  }

  function resetDownstream(state) {
    state.reached = 1;
    state.groups = [];
    state.nextGroup = 1;
    state.exported = null;
  }

  async function run(state, body, onResult) {
    if (active()) return;
    busy = "running";
    jobMessage = "正在采集…";
    notify(state, "");
    try {
      const result = await job.run({ ...body, auto_login: state.autoLogin });
      if (result) {
        state.path = result.path;
        state.sources = result.sources || [];
        onResult(result);
      }
    } catch (error) {
      notify(state, error.message, true);
    } finally {
      if (state.autoLogin) {
        for (const key of ["rednote", "douyin", "weibo"]) refreshSession(key);
      }
      if (active()) busy = "idle";
      render();
    }
  }

  async function loadProfiles(state, profiles) {
    await run(state, { kind: "profiles", days: state.query.days, profiles }, ({ items }) => {
      for (const result of items) {
        const profile = state.profileCache.get(result.id);
        if (profile) Object.assign(profile, result);
      }
    });
  }

  function openProfiles(state) {
    state.profiles = state.candidates.filter((row) => state.selected.has(row.id)).map((row) => {
      if (!state.profileCache.has(row.id)) state.profileCache.set(row.id, { ...row, note: "" });
      return state.profileCache.get(row.id);
    });
    if (!state.profiles.length) return;
    if (!state.profiles.some((profile) => profile.id === state.activeProfile)) state.activeProfile = state.profiles[0].id;
    go(state, 2);
    loadProfiles(state, state.profiles);
  }

  function openRelations(state) {
    const targets = state.profiles.filter((profile) => profile.status === "ready" && profile.platform !== "github" && profile.activities?.length);
    go(state, 3);
    if (!targets.length) return notify(state, "已核验主页没有可展开的社交动态");
    run(state, { kind: "relations", profiles: targets }, ({ groups }) => {
      state.groups = groups;
      state.nextGroup = groups.length + 1;
    });
  }

  async function downloadReport(state) {
    if (state.exporting || !state.profiles.length) return;
    state.exporting = true;
    notify(state, "");
    try {
      state.exported = await api("/api/accounts/report", { method: "POST", body: buildReport(state) });
    } catch (error) {
      notify(state, error.message, true);
    } finally {
      state.exporting = false;
      if (current() === state) render();
    }
  }

  async function refreshSession(platform, action) {
    const base = "/api/accounts/session/" + platform;
    try {
      let status = await api(base + (action ? "/" + action : ""), action ? { method: "POST" } : {});
      sessions.set(platform, status);
      render();
      while (status.state === "pending" && sessions.get(platform) === status) {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        if (sessions.get(platform) !== status) return;
        status = await api(base);
        sessions.set(platform, status);
        render();
      }
    } catch (error) {
      sessions.set(platform, { message: error.message });
      render();
    }
  }

  root.addEventListener("submit", (event) => {
    const type = event.target.dataset.form;
    if (!type) return;
    event.preventDefault();
    const state = current();
    const fields = new FormData(event.target);
    if (type === "rank") {
      state.query = { keyword: fields.get("keyword").trim(), platforms: fields.getAll("platform"), days: state.query.days };
      if (!state.query.platforms.length || !state.query.keyword) return notify(state, "请填写关键词并至少选择一个平台", true);
      run(state, { kind: "search", ...state.query }, ({ items }) => {
        state.candidates = items;
        state.selected = new Set(items.map((row) => row.id).filter((id) => state.selected.has(id)));
        resetDownstream(state);
        notify(state, `找到 ${items.length} 个公开候选`);
      });
    } else if (type === "add") {
      try {
        const row = parseAccountLink(state.url);
        if (state.candidates.some((item) => item.id === row.id)) throw new Error("这个主页已经在候选列表中");
        if (state.candidates.length >= 10) throw new Error("每次最多核验 10 个主页");
        state.candidates.push(row);
        state.selected.add(row.id);
        state.url = "";
        resetDownstream(state);
        notify(state, "已添加 " + row.handle);
      } catch (error) {
        notify(state, error.message, true);
      }
    }
  });

  root.addEventListener("input", ({ target }) => {
    const input = target;
    const state = current();
    if (input.name === "profile-url") state.url = input.value;
    if (input.name === "keyword") state.query.keyword = input.value;
    if (input.name === "profile-note") {
      const profile = state.profileCache.get(state.activeProfile);
      if (profile) profile.note = input.value;
      state.exported = null;
    }
    if (input.name === "group-name") {
      const group = state.groups[Number(input.dataset.group)];
      group.name = input.value.trim() || "分组 " + (Number(input.dataset.group) + 1);
      for (const option of root.querySelectorAll('[name="member-group"] option')) {
        if (option.value === input.dataset.group) option.textContent = group.name;
      }
      state.exported = null;
    }
  });

  root.addEventListener("change", ({ target: input }) => {
    const state = current();
    if (input.name === "auto-login") state.autoLogin = input.checked;
    if (input.name === "platform") {
      state.query.platforms = [...root.querySelectorAll('[name="platform"]:checked')].map((item) => item.value);
    } else if (input.name === "days") {
      state.query.days = Number(input.value);
    } else if (input.name === "candidate") {
      if (input.checked) state.selected.add(input.value);
      else state.selected.delete(input.value);
      resetDownstream(state);
      notify(state, "");
    } else if (input.name === "member-group") {
      const source = state.groups[Number(input.dataset.group)];
      const target = state.groups[Number(input.value)];
      const member = source.members[Number(input.dataset.member)];
      if (target && member) {
        moveMember(state.groups, source.id, target.id, member.id);
        state.exported = null;
        notify(state, "已将 " + member.name + " 移至「" + target.name + "」");
      }
    }
  });

  root.addEventListener("click", async (event) => {
    const link = event.target.closest("a[data-external]");
    if (link && typeof window.desktop?.openPublicLink === "function") {
      event.preventDefault();
      window.desktop.openPublicLink(link.href).catch(console.error);
      return;
    }
    const button = event.target.closest("button[data-action]");
    if (!button || button.disabled) return;
    const state = current();
    switch (button.dataset.action) {
      case "mode": mode = button.dataset.mode; render(); break;
      case "stop":
        try { await job.stop(); } catch (error) { notify(state, "停止失败，" + error.message, true); }
        break;
      case "session": refreshSession(button.dataset.platform, button.dataset.command); break;
      case "step": go(state, Number(button.dataset.step)); break;
      case "profiles": openProfiles(state); break;
      case "profile": state.activeProfile = state.profiles[Number(button.dataset.index)].id; render(); break;
      case "retry-profile": loadProfiles(state, [state.profileCache.get(state.activeProfile)]); break;
      case "relations": openRelations(state); break;
      case "add-group":
        state.groups.push({ id: "manual-" + state.nextGroup, name: "分组 " + state.nextGroup++, members: [] });
        state.exported = null;
        render();
        root.querySelector('.group-card:last-child [name="group-name"]')?.select();
        break;
      case "report": go(state, 4); break;
      case "export": await downloadReport(state); break;
      case "copy-path":
        try { await navigator.clipboard.writeText(state.exported.path); notify(state, "已复制报告路径"); }
        catch { notify(state, "可选中报告路径后手动复制", true); }
        break;
    }
  });

  render();
  for (const platform of platforms.filter((item) => item.id !== "github")) refreshSession(platform.id);
  job.resume().then((result) => {
    if (!result) return;
    const state = workspaces.search;
    if (result.kind === "search") state.candidates = result.items;
    state.path = result.path;
    state.sources = result.sources || [];
    notify(state, "采集已完成，结果已保存");
  }).catch((error) => notify(current(), error.message, true));
}
