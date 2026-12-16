import { platforms } from "./demo-data.js";
import { platformLabel } from "./workflow.js";

const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);

const steps = [
  ["筛选账号", "匹配示例或导入主页"],
  ["核验主页", "查看资料并记录笔记"],
  ["关系分组", "整理示例周边账号"],
  ["导出报告", "保存 Markdown"],
];

function platformIcon(id) {
  const platform = platforms.find((item) => item.id === id);
  return `<span class="platform-icon ${platform?.tone || ""}" aria-hidden="true">${escape(platform?.mark || "?")}</span>`;
}

function stepBar(state, mode) {
  return `<ol class="account-steps" aria-label="账号整理进度">${steps.map(([title, detail], index) => {
    const number = index + 1;
    const unavailable = number > state.reached || (number === 3 && mode === "manual");
    return `<li><button type="button" class="account-step" data-action="step" data-step="${number}" ${number === state.step ? 'aria-current="step"' : ""} ${unavailable ? "disabled" : ""}>
      <span class="step-number">${number}</span><span class="step-text"><strong>${title}</strong><small>${detail}</small></span>
    </button></li>`;
  }).join("")}</ol>`;
}

function accountInputs(state, mode) {
  if (mode === "manual") {
    return `<h2>添加授权主页</h2><p class="account-note">录入本人或已获授权的公开账号主页。</p>
      <form data-form="add" class="profile-import">
        <label>主页链接<input name="profile-url" type="text" inputmode="url" placeholder="https://github.com/your-name" maxlength="500" value="${escape(state.url)}" required /></label>
        <button type="submit" class="btn primary">添加到候选</button>
      </form>
      <ul class="platform-support">${platforms.map((platform) => `<li>${platformIcon(platform.id)}<strong>${platform.label}</strong><span>${platform.id === "github" ? "读取公开主页" : "链接与笔记"}</span></li>`).join("")}</ul>`;
  }
  const fields = [
    ["alias", "曾用网名", "如 青岚"],
    ["interests", "兴趣爱好", "如 开源、摄影"],
    ["organization", "示例单位", "如 松桥实验室"],
    ["field", "示例行业", "如 软件开发"],
    ["age", "示例年龄段", "如 18-24"],
    ["education", "示例学历", "如 本科"],
  ];
  return `<h2>搜索线索</h2><p class="account-note">在线索库中匹配虚构账号。可调整条件查看排序结果。</p>
    <form data-form="rank">
      <div class="form-grid account-fields">${fields.map(([name, label, placeholder]) => `<label>${label}
        <input type="text" name="${name}" maxlength="100" value="${escape(state.query[name])}" placeholder="${placeholder}" /></label>`).join("")}</div>
      <fieldset class="platform-filter"><legend>选择平台</legend><div class="platform-options">${platforms.map((platform) => `<label class="platform-option">
        ${platformIcon(platform.id)} <span>${platform.label}</span>
        <input type="checkbox" name="platform" value="${platform.id}" ${state.query.platforms.includes(platform.id) ? "checked" : ""} />
      </label>`).join("")}</div></fieldset>
      <div class="account-actions"><button type="submit" class="btn primary">匹配候选账号</button><button type="button" class="btn ghost" data-action="reset">重置示例</button></div>
    </form>`;
}

function candidateList(state, mode) {
  const rows = state.candidates;
  return `<section class="card candidate-card">
    <header class="account-card-head"><div><h2>候选账号</h2><p class="account-note">${mode === "demo" ? "按线索重合度排序，最多显示 10 条。" : "勾选要纳入笔记和报告的主页。"}</p></div><span class="tag">${rows.length} 条</span></header>
    ${rows.length ? `<div class="candidate-list">${rows.map((row) => `<label class="candidate-row">
      <input type="checkbox" name="candidate" value="${escape(row.id)}" ${state.selected.has(row.id) ? "checked" : ""} />
      ${platformIcon(row.platform)}
      <span class="candidate-identity"><strong>${escape(row.name)}</strong><small>@${escape(row.handle)} · ${escape(platformLabel(row.platform))}</small></span>
      ${row.score == null ? '<span class="tag">手动添加</span>' : `<span class="candidate-score"><strong>${row.score}<small>%</small></strong><span class="score-track"><span style="width:${row.score}%"></span></span><small>${escape(row.reasons.join(" · "))}</small></span>`}
    </label>`).join("")}</div>` : `<div class="empty"><strong>${mode === "demo" ? "没有匹配项" : "暂无主页"}</strong><span>${mode === "demo" ? "调整网名、关键词或平台后再试。" : "添加主页后即可核验资料。"}</span></div>`}
    <footer class="account-card-footer"><span>已选择 <strong>${state.selected.size}</strong> 个账号</span><button class="btn primary" type="button" data-action="profiles" ${state.selected.size ? "" : "disabled"}>核验主页 <span aria-hidden="true">→</span></button></footer>
  </section>`;
}

function profileDetail(profile) {
  return `<div class="profile-heading">${platformIcon(profile.platform)}
    <div><h2>${escape(profile.name)}</h2><p class="account-note">@${escape(profile.handle)} · ${escape(platformLabel(profile.platform))}</p></div>
    <span class="tag">${escape(profile.source)}</span></div>
    ${profile.status === "loading" ? '<div class="empty" role="status">正在读取 GitHub 主页…</div>' : ""}
    ${profile.error ? `<div role="status" class="error-box">${escape(profile.error)}</div>` : ""}
    ${profile.bio ? `<p class="profile-bio">${escape(profile.bio)}</p>` : ""}
    ${profile.stats?.length ? `<div class="profile-stats">${profile.stats.map((stat) => `<div><strong>${escape(stat.value)}</strong><small>${escape(stat.label)}</small></div>`).join("")}</div>` : ""}
    <div class="account-actions">
      ${profile.url ? `<a class="btn ghost" href="${escape(profile.url)}" target="_blank" rel="noreferrer noopener">打开公开主页 ↗</a>` : ""}
      ${profile.error ? '<button type="button" class="btn ghost" data-action="retry-profile">重试读取</button>' : ""}
    </div>
    <label class="note-label">核验笔记
      <textarea name="profile-note" rows="4" maxlength="1500" placeholder="记录这个主页的核验要点">${escape(profile.note)}</textarea>
    </label>`;
}

function profilePanel(state, mode) {
  const profile = state.profiles.find((item) => item.id === state.activeProfile) ?? state.profiles[0];
  return `<div class="account-layout account-layout-review">
    <section class="card profile-list-card"><div class="account-card-head"><h2>待核验主页</h2><span class="tag">${state.profiles.length} 个</span></div>
      <div class="profile-list">${state.profiles.map((item, index) => `<button class="profile-choice" data-action="profile" data-index="${index}" ${item.id === profile?.id ? 'aria-pressed="true"' : 'aria-pressed="false"'}>
        ${platformIcon(item.platform)}<span><strong>${escape(item.name)}</strong><small>${escape(platformLabel(item.platform))}</small></span></button>`).join("")}</div>
    </section>
    <section class="card profile-detail-card">${profile ? profileDetail(profile) : '<div class="empty">请选择要核验的账号</div>'}
      <footer class="account-card-footer"><button type="button" class="btn ghost" data-action="step" data-step="1">返回筛选</button>
        <div class="account-actions">${mode === "demo" ? '<button type="button" class="btn ghost" data-action="relations">展开示例关系</button>' : ""}<button type="button" class="btn primary" data-action="report">查看报告 →</button></div></footer>
    </section></div>`;
}

function relationsPanel(state) {
  return `<section class="card relation-board">
    <header class="account-card-head"><div><h2>示例关系分组</h2><p class="account-note">按虚构讨论和互相关注记录汇总。可修改分组名称或调整账号归属。</p></div><button type="button" class="btn ghost" data-action="add-group">＋ 新建分组</button></header>
    ${state.groups.length ? `<div class="group-grid">${state.groups.map((group, groupIndex) => `<article class="group-card">
      <header><input type="text" name="group-name" data-group="${groupIndex}" aria-label="分组名称" value="${escape(group.name)}" maxlength="60" /><span class="tag">${group.members.length} 个账号</span></header>
      <div class="group-members">${group.members.map((member, memberIndex) => `<div class="group-member">${platformIcon(member.platform)}<div><strong>${escape(member.name)}</strong><small>${escape(member.note)} · ${member.count} 次</small></div>
        <select name="member-group" data-group="${groupIndex}" data-member="${memberIndex}" aria-label="调整 ${escape(member.name)} 的归属">
          ${state.groups.map((target, index) => `<option value="${index}" ${index === groupIndex ? "selected" : ""}>${escape(target.name)}</option>`).join("")}
        </select></div>`).join("") || '<p class="empty">暂无账号，可从其他分组移动</p>'}</div></article>`).join("")}</div>`
      : '<div class="empty"><strong>暂无高频示例互动</strong><span>可返回筛选页选择其他示例账号。</span></div>'}
    <footer class="account-card-footer"><button type="button" class="btn ghost" data-action="step" data-step="2">返回核验</button><button type="button" class="btn primary" data-action="report">查看报告 →</button></footer></section>`;
}

function reportPanel(state, report) {
  return `<section class="card report-card"><header class="account-card-head"><div><h2>报告预览</h2><p class="account-note">Markdown 文件会保存到当前采集路径下的 reports/accounts。</p></div><span class="tag">.md</span></header>
    <pre class="report-preview" aria-label="报告内容">${escape(report.markdown)}</pre>
    ${state.exported ? `<div class="report-saved" role="status"><strong>已导出</strong><span>${escape(state.exported.path)}</span><button type="button" class="btn ghost" data-action="copy-path">复制路径</button></div>` : ""}
    <footer class="account-card-footer"><button type="button" class="btn ghost" data-action="step" data-step="${state.reached >= 3 && state.groups.length ? 3 : 2}">返回编辑</button>
      <button type="button" class="btn primary" data-action="export" ${state.exporting ? "disabled" : ""}>${state.exporting ? "正在导出…" : "导出 Markdown"}</button></footer></section>`;
}

export function renderAccounts(root, state, mode, report) {
  root.innerHTML = `<div class="account-workflow">
    <div class="account-toolbar"><div class="mode-tabs" aria-label="账号来源">
      <button type="button" data-action="mode" data-mode="demo" aria-pressed="${mode === "demo"}">示例匹配</button>
      <button type="button" data-action="mode" data-mode="manual" aria-pressed="${mode === "manual"}">手动添加</button>
    </div><div class="row gap"><span class="account-mode-note"><span aria-hidden="true"></span>${mode === "demo" ? "虚构账号与互动记录" : "本人或已获授权的公开主页"}</span><a href="#pruned" class="btn ghost" data-pruned-mode="accounts">剪枝记录</a></div></div>
    ${stepBar(state, mode)}
    ${state.message ? `<p class="account-message ${state.error ? "is-error" : ""}" role="status">${escape(state.message)}</p>` : ""}
    ${state.step === 1 ? `<div class="account-layout"><section class="card account-input-card">${accountInputs(state, mode)}</section>${candidateList(state, mode)}</div>` : ""}
    ${state.step === 2 ? profilePanel(state, mode) : ""}
    ${state.step === 3 ? relationsPanel(state) : ""}
    ${state.step === 4 ? reportPanel(state, report) : ""}
  </div>`;
}
