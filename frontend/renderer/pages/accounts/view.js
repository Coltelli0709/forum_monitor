import { platforms, platformLabel } from "./workflow.js";

const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);

const steps = [
  ["筛选账号", "搜索或导入公开主页"],
  ["核验主页", "查看资料和动态"],
  ["关系分组", "整理公开互动"],
  ["导出报告", "保存 Markdown"],
];

function platformIcon(id) {
  const platform = platforms.find((item) => item.id === id);
  return `<span class="platform-icon ${platform?.tone || ""}" aria-hidden="true">${escape(platform?.mark || "?")}</span>`;
}

function stepBar(state) {
  return `<ol class="account-steps" aria-label="账号整理进度">${steps.map(([title, detail], index) => {
    const number = index + 1;
    const unavailable = number > state.reached;
    return `<li><button type="button" class="account-step" data-action="step" data-step="${number}" ${number === state.step ? 'aria-current="step"' : ""} ${unavailable ? "disabled" : ""}>
      <span class="step-number">${number}</span><span class="step-text"><strong>${title}</strong><small>${detail}</small></span>
    </button></li>`;
  }).join("")}</ol>`;
}

function accountInputs(state, mode, busy) {
  if (mode === "manual") {
    return `<h2>添加授权主页</h2><p class="account-note">录入本人或已获授权的公开账号主页。</p>
      <form data-form="add" class="profile-import">
        <label>主页链接<input name="profile-url" type="text" inputmode="url" placeholder="https://github.com/your-name" maxlength="1000" value="${escape(state.url)}" required /></label>
        <button type="submit" class="btn primary">添加到候选</button>
      </form>
      <ul class="platform-support">${platforms.map((platform) => `<li>${platformIcon(platform.id)}<strong>${platform.label}</strong><span>读取公开主页</span></li>`).join("")}</ul>`;
  }
  return `<h2>搜索公开账号</h2><p class="account-note">使用公开账号名称或机构名称检索。候选需在主页核对。</p>
    <form data-form="rank">
      <div class="form-grid account-fields"><label class="full">账号名或机构关键词
        <input type="text" name="keyword" maxlength="100" value="${escape(state.query.keyword)}" placeholder="例如 microsoft" required /></label></div>
      <fieldset class="platform-filter"><legend>选择平台</legend><div class="platform-options">${platforms.map((platform) => `<label class="platform-option">
        ${platformIcon(platform.id)} <span>${platform.label}</span>
        <input type="checkbox" name="platform" value="${platform.id}" ${state.query.platforms.includes(platform.id) ? "checked" : ""} />
      </label>`).join("")}</div></fieldset>
      <div class="account-actions"><button type="submit" class="btn primary" ${busy ? "disabled" : ""}>搜索候选账号</button></div>
    </form>`;
}

function candidateList(state, mode, busy) {
  const rows = state.candidates;
  return `<section class="card candidate-card">
    <header class="account-card-head"><div><h2>候选账号</h2><p class="account-note">${mode === "search" ? "按公开名称匹配度排序，最多显示 10 条。" : "勾选要纳入笔记和报告的主页。"}</p></div><span class="tag">${rows.length} 条</span></header>
    ${rows.length ? `<div class="candidate-list">${rows.map((row) => `<label class="candidate-row">
      <input type="checkbox" name="candidate" value="${escape(row.id)}" ${state.selected.has(row.id) ? "checked" : ""} />
      ${platformIcon(row.platform)}
      <span class="candidate-identity"><strong>${escape(row.name)}</strong><small>@${escape(row.handle)} · ${escape(platformLabel(row.platform))}</small></span>
      ${row.score == null ? '<span class="tag">手动添加</span>' : `<span class="candidate-score"><strong>${row.score}<small>%</small></strong><span class="score-track"><span style="width:${row.score}%"></span></span><small>${escape(row.reasons.join(" · "))}</small></span>`}
    </label>`).join("")}</div>` : `<div class="empty"><strong>暂无候选主页</strong><span>${mode === "search" ? "选择平台后搜索公开账号。" : "添加主页后即可核验资料。"}</span></div>`}
    <footer class="account-card-footer"><label>近期动态 <select name="days">${[7, 30, 90].map((days) => `<option value="${days}" ${state.query.days === days ? "selected" : ""}>近 ${days} 天</option>`).join("")}</select></label><button class="btn primary" type="button" data-action="profiles" ${state.selected.size && !busy ? "" : "disabled"}>核验已选 ${state.selected.size} 个主页</button></footer>
  </section>`;
}

function external(url, text, style = "") {
  try {
    const target = new URL(url);
    if (target.protocol !== "https:" || target.username || target.password || target.port) return "";
    return `<a ${style ? `class="${style}"` : ""} data-external href="${escape(target.href)}" target="_blank" rel="noreferrer noopener">${escape(text)}</a>`;
  } catch { return ""; }
}

function profileDetail(profile, busy) {
  return `<div class="profile-heading">${platformIcon(profile.platform)}
    <div><h2>${escape(profile.name)}</h2><p class="account-note">@${escape(profile.handle)} · ${escape(platformLabel(profile.platform))}</p></div>
    <span class="tag">${escape(profile.source)}</span></div>
    ${profile.error ? `<div role="status" class="error-box">${escape(profile.error)}</div>` : ""}
    ${profile.bio ? `<p class="profile-bio">${escape(profile.bio)}</p>` : ""}
    ${profile.stats?.length ? `<div class="profile-stats">${profile.stats.map((stat) => `<div><strong>${escape(stat.value)}</strong><small>${escape(stat.label)}</small></div>`).join("")}</div>` : ""}
    <div class="account-actions">
      ${external(profile.url, "打开公开主页 ↗", "btn ghost")}
      ${profile.error || profile.status !== "ready" ? `<button type="button" class="btn ghost" data-action="retry-profile" ${busy ? "disabled" : ""}>读取主页</button>` : ""}
    </div>
    ${profile.activities?.length || profile.activity_note ? `<div class="account-activity"><h3>近期公开动态</h3>
      ${profile.activity_note ? `<p class="muted">${escape(profile.activity_note)}</p>` : ""}
      ${(profile.activities || []).map((activity) => `<article><span class="muted">${escape(activity.date || "未标日期")}</span> ${external(activity.url, activity.title)}${activity.content ? `<p>${escape(activity.content)}</p>` : ""}</article>`).join("")}</div>` : ""}
    <label class="note-label">核验笔记
      <textarea name="profile-note" rows="4" maxlength="1500" placeholder="记录这个主页的核验要点">${escape(profile.note)}</textarea>
    </label>`;
}

function profilePanel(state, busy) {
  const profile = state.profiles.find((item) => item.id === state.activeProfile) ?? state.profiles[0];
  return `<div class="account-layout account-layout-review">
    <section class="card profile-list-card"><div class="account-card-head"><h2>待核验主页</h2><span class="tag">${state.profiles.length} 个</span></div>
      <div class="profile-list">${state.profiles.map((item, index) => `<button class="profile-choice" data-action="profile" data-index="${index}" ${item.id === profile?.id ? 'aria-pressed="true"' : 'aria-pressed="false"'}>
        ${platformIcon(item.platform)}<span><strong>${escape(item.name)}</strong><small>${escape(platformLabel(item.platform))}</small></span></button>`).join("")}</div>
    </section>
    <section class="card profile-detail-card">${profile ? profileDetail(profile, busy) : '<div class="empty">请选择要核验的账号</div>'}
      <footer class="account-card-footer"><button type="button" class="btn ghost" data-action="step" data-step="1">返回筛选</button>
        <div class="account-actions"><button type="button" class="btn ghost" data-action="relations" ${busy ? "disabled" : ""}>读取公开互动</button><button type="button" class="btn primary" data-action="report" ${busy ? "disabled" : ""}>查看报告 →</button></div></footer>
    </section></div>`;
}

function relationsPanel(state) {
  return `<section class="card relation-board">
    <header class="account-card-head"><div><h2>公开互动分组</h2><p class="account-note">按公开动态下可见的评论汇总，每个账号保留来源。可重命名分组和移动条目。</p></div><button type="button" class="btn ghost" data-action="add-group">＋ 新建分组</button></header>
    ${state.groups.length ? `<div class="group-grid">${state.groups.map((group, groupIndex) => `<article class="group-card">
      <header><input type="text" name="group-name" data-group="${groupIndex}" aria-label="分组名称" value="${escape(group.name)}" maxlength="60" /><span class="tag">${group.members.length} 个账号</span></header>
      <div class="group-members">${group.members.map((member, memberIndex) => `<div class="group-member">${platformIcon(member.platform)}<div><strong>${external(member.url, member.name)}</strong><small>${escape(member.note)} · ${member.count} 次 ${external(member.evidence?.[0], "查看证据")}</small></div>
        <select name="member-group" data-group="${groupIndex}" data-member="${memberIndex}" aria-label="调整 ${escape(member.name)} 的归属">
          ${state.groups.map((target, index) => `<option value="${index}" ${index === groupIndex ? "selected" : ""}>${escape(target.name)}</option>`).join("")}
        </select></div>`).join("") || '<p class="empty">暂无账号，可从其他分组移动</p>'}</div></article>`).join("")}</div>`
      : '<div class="empty">暂无达到阈值的公开互动账号。</div>'}
    <footer class="account-card-footer"><button type="button" class="btn ghost" data-action="step" data-step="2">返回核验</button><button type="button" class="btn primary" data-action="report">查看报告 →</button></footer></section>`;
}

function reportPanel(state, report) {
  return `<section class="card report-card"><header class="account-card-head"><div><h2>报告预览</h2><p class="account-note">Markdown 文件会保存到当前采集路径下的 reports/accounts。</p></div><span class="tag">.md</span></header>
    <pre class="report-preview" aria-label="报告内容">${escape(report.markdown)}</pre>
    ${state.exported ? `<div class="report-saved" role="status"><strong>已导出</strong><span>${escape(state.exported.path)}</span><button type="button" class="btn ghost" data-action="copy-path">复制路径</button></div>` : ""}
    <footer class="account-card-footer"><button type="button" class="btn ghost" data-action="step" data-step="${state.reached >= 3 && state.groups.length ? 3 : 2}">返回编辑</button>
      <button type="button" class="btn primary" data-action="export" ${state.exporting ? "disabled" : ""}>${state.exporting ? "正在导出…" : "导出 Markdown"}</button></footer></section>`;
}

export function renderAccounts(root, state, mode, report, task) {
  const busy = ["running", "stopping"].includes(task.busy);
  root.innerHTML = `<div class="account-workflow">
    <div class="account-toolbar"><div class="mode-tabs" aria-label="账号来源">
      <button type="button" data-action="mode" data-mode="search" aria-pressed="${mode === "search"}">公开检索</button>
      <button type="button" data-action="mode" data-mode="manual" aria-pressed="${mode === "manual"}">手动添加</button>
    </div><div class="row gap">${task.jobMessage ? `<span class="account-mode-note" role="status">${escape(task.jobMessage)}</span>` : ""}<button type="button" class="btn danger" data-action="stop" ${task.busy === "running" ? "" : "disabled"}>停止</button><a href="#pruned" class="btn ghost" data-pruned-mode="accounts">剪枝记录</a></div></div>
    <details class="card account-sessions" ${task.sessionOpen ? "open" : ""}><summary>本机平台会话</summary>
      <div class="account-session-grid">${platforms.filter((platform) => platform.id !== "github").map(({ id, label }) => {
        const session = task.sessions.get(id) || {};
        return `<div><strong>${label}</strong><p class="muted">${escape(session.message || (session.logged_in ? "会话已保存" : "使用访客范围"))}</p>
          <button class="btn ghost" type="button" data-action="session" data-platform="${id}" data-command="start" ${session.state === "pending" ? "disabled" : ""}>打开登录窗口</button>
          <button class="btn ghost" type="button" data-action="session" data-platform="${id}" data-command="logout" ${session.logged_in || session.state === "pending" ? "" : "disabled"}>清除会话</button></div>`;
      }).join("")}</div></details>
    <label class="row gap"><input type="checkbox" name="auto-login" ${state.autoLogin ? "checked" : ""} ${busy ? "disabled" : ""} />搜索或核验前依次打开未登录的平台，登录后自动继续（GitHub 直接检索）</label>
    ${stepBar(state)}
    ${state.message ? `<p class="account-message ${state.error ? "is-error" : ""}" role="status">${escape(state.message)}</p>` : ""}
    ${state.step === 1 ? `<div class="account-layout"><section class="card account-input-card">${accountInputs(state, mode, busy)}</section>${candidateList(state, mode, busy)}</div>` : ""}
    ${state.step === 2 ? profilePanel(state, busy) : ""}
    ${state.step === 3 ? relationsPanel(state) : ""}
    ${state.step === 4 ? reportPanel(state, report) : ""}
    ${state.sources.length || state.path ? `<section class="card"><h2>来源与保存位置</h2>${state.sources.map((source) => `<p>${escape(source.name)} · ${source.count} 条 · ${escape(source.message)}</p>`).join("")}<p class="muted observation-path">${escape(state.path)}</p></section>` : ""}
  </div>`;
}
