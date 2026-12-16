import { api } from "../../shared/api.js";
import { exampleQuery } from "./demo-data.js";
import { buildReport } from "./report.js";
import { renderAccounts } from "./view.js";
import { clueKeys, groupLabel, moveMember, organizeSampleRelations, parseAccountLink, rankSamples } from "./workflow.js";

function newWorkspace(mode) {
  const query = { ...exampleQuery, platforms: [...exampleQuery.platforms] };
  return {
    mode, query, step: 1, reached: 1, url: "", message: "", error: false,
    candidates: mode === "demo" ? rankSamples(query).candidates : [],
    selected: new Set(), profiles: [], profileCache: new Map(), activeProfile: "",
    groups: [], nextGroup: 1, relationsBuilt: false, exported: null, exporting: false,
  };
}

export function mountAccounts(root) {
  const workspaces = { demo: newWorkspace("demo"), manual: newWorkspace("manual") };
  let mode = "demo";
  const current = () => workspaces[mode];

  function render() {
    const state = current();
    const focusedNote = document.activeElement?.name === "profile-note" && root.contains(document.activeElement)
      ? document.activeElement : null;
    const selection = focusedNote ? [focusedNote.selectionStart, focusedNote.selectionEnd] : null;
    const listScroll = root.querySelector(".candidate-list")?.scrollTop;
    renderAccounts(root, state, mode, state.step === 4 ? buildReport(state) : null);
    if (listScroll) {
      const list = root.querySelector(".candidate-list");
      if (list) list.scrollTop = listScroll;
    }
    if (selection) {
      const note = root.querySelector('[name="profile-note"]');
      note?.focus({ preventScroll: true });
      note?.setSelectionRange(...selection);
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

  async function savePruned(state, stage, rows) {
    if (!rows.length) return;
    try {
      await api("/api/pruned/accounts", { method: "POST", body: { stage, rows } });
    } catch (error) {
      notify(state, "剪枝记录保存失败，" + error.message, true);
    }
  }

  function resetDownstream(state) {
    state.reached = 1;
    state.groups = [];
    state.relationsBuilt = false;
    state.nextGroup = 1;
    state.exported = null;
  }

  async function loadGitHub(state, profile) {
    profile.status = "loading";
    profile.error = "";
    if (current() === state) render();
    try {
      const result = await api("/api/accounts/github/profile", { method: "POST", body: { handle: profile.handle } });
      Object.assign(profile, result, { status: "ready" });
    } catch (error) {
      profile.status = "error";
      profile.error = error.message;
    }
    if (current() === state) render();
  }

  function openProfiles(state) {
    state.profiles = state.candidates.filter((row) => state.selected.has(row.id)).map((row) => {
      if (!state.profileCache.has(row.id)) state.profileCache.set(row.id, { ...row, note: "" });
      const profile = state.profileCache.get(row.id);
      if (row.score != null) profile.score = row.score;
      return profile;
    });
    if (!state.profiles.length) return;
    if (!state.profiles.some((profile) => profile.id === state.activeProfile)) state.activeProfile = state.profiles[0].id;
    go(state, 2);
    if (state.mode === "manual") {
      for (const profile of state.profiles) {
        if (profile.platform === "github" && !profile.status) loadGitHub(state, profile);
      }
    }
  }

  function openRelations(state) {
    if (state.mode !== "demo") return;
    if (!state.relationsBuilt) {
      const { groups, pruned } = organizeSampleRelations(state.profiles);
      state.groups = groups;
      savePruned(state, "示例互动筛选", pruned);
      state.nextGroup = state.groups.length + 1;
      state.relationsBuilt = true;
    }
    go(state, 3);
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

  root.addEventListener("submit", (event) => {
    const type = event.target.dataset.form;
    if (!type) return;
    event.preventDefault();
    const state = current();
    const fields = new FormData(event.target);
    if (type === "rank") {
      for (const key of clueKeys) state.query[key] = fields.get(key).trim();
      state.query.platforms = fields.getAll("platform");
      if (!state.query.platforms.length) return notify(state, "请至少选择一个平台", true);
      if (!clueKeys.some((key) => state.query[key])) {
        return notify(state, "请填写至少一条示例线索", true);
      }
      const { candidates, pruned } = rankSamples(state.query);
      state.candidates = candidates;
      state.selected = new Set(state.candidates.map((row) => row.id).filter((id) => state.selected.has(id)));
      resetDownstream(state);
      notify(state, "已匹配 " + state.candidates.length + " 个示例账号");
      savePruned(state, "示例候选匹配", pruned);
    } else if (type === "add") {
      try {
        const row = parseAccountLink(state.url);
        if (state.candidates.some((item) => item.id === row.id)) throw new Error("这个主页已经在候选列表中");
        if (state.candidates.length >= 10) throw new Error("每次最多整理 10 个主页");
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

  root.addEventListener("input", (event) => {
    const input = event.target;
    const state = current();
    if (input.name === "profile-url") state.url = input.value;
    if (clueKeys.includes(input.name)) state.query[input.name] = input.value;
    if (input.name === "profile-note") {
      const profile = state.profileCache.get(state.activeProfile);
      if (profile) profile.note = input.value;
      state.exported = null;
    }
    if (input.name === "group-name") {
      const group = state.groups[Number(input.dataset.group)];
      group.name = input.value.trim() || groupLabel(Number(input.dataset.group) + 1);
      for (const option of root.querySelectorAll('[name="member-group"] option')) {
        if (option.value === input.dataset.group) option.textContent = group.name;
      }
      state.exported = null;
    }
  });

  root.addEventListener("change", (event) => {
    const input = event.target;
    const state = current();
    if (input.name === "platform") {
      state.query.platforms = [...root.querySelectorAll('[name="platform"]:checked')].map((item) => item.value);
    } else if (input.name === "candidate") {
      if (input.checked) state.selected.add(input.value);
      else state.selected.delete(input.value);
      resetDownstream(state);
      notify(state, "");
      const replacement = [...root.querySelectorAll('[name="candidate"]')].find((item) => item.value === input.value);
      replacement?.focus({ preventScroll: true });
    } else if (input.name === "group-name") {
      input.value = state.groups[Number(input.dataset.group)].name;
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
    const button = event.target.closest("button[data-action]");
    if (!button || button.disabled) return;
    const state = current();
    switch (button.dataset.action) {
      case "mode":
        mode = button.dataset.mode;
        render();
        break;
      case "step":
        if (button.dataset.step === "3") openRelations(state);
        else go(state, Number(button.dataset.step));
        break;
      case "reset":
        workspaces.demo = newWorkspace("demo");
        render();
        break;
      case "profiles":
        openProfiles(state);
        break;
      case "profile":
        state.activeProfile = state.profiles[Number(button.dataset.index)].id;
        render();
        break;
      case "retry-profile":
        loadGitHub(state, state.profileCache.get(state.activeProfile));
        break;
      case "relations":
        openRelations(state);
        break;
      case "add-group":
        state.groups.push({ id: "manual-" + state.nextGroup, name: groupLabel(state.nextGroup++), members: [] });
        state.exported = null;
        render();
        root.querySelector('.group-card:last-child [name="group-name"]')?.select();
        break;
      case "report":
        go(state, 4);
        break;
      case "export":
        await downloadReport(state);
        break;
      case "copy-path":
        try {
          await navigator.clipboard.writeText(state.exported.path);
          notify(state, "已复制报告路径");
        } catch {
          notify(state, "可选中报告路径后手动复制", true);
        }
        break;
    }
  });

  render();
}
