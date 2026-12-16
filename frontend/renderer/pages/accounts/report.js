import { platformLabel } from "./workflow.js";

export function buildReport({ mode, query, profiles, groups }) {
  const title = "公开账号资料报告";
  const lines = ["# " + title, "", "生成时间 " + new Date().toLocaleString("zh-CN"), ""];
  if (mode === "search") {
    lines.push("- 关键词 " + query.keyword.trim(), "- 平台 " + query.platforms.map(platformLabel).join("、"), "");
  }
  lines.push("## 已核验账号", "");
  for (const profile of profiles) {
    lines.push("### " + profile.name + " · " + platformLabel(profile.platform), "", "- 账号 @" + profile.handle);
    lines.push("- 来源 " + (profile.source ?? "手动添加"));
    if (profile.url) lines.push("- 主页 " + profile.url);
    if (profile.score != null) lines.push("- 公开名称匹配度 " + profile.score + "%");
    if (profile.bio) lines.push("", profile.bio);
    if (profile.stats?.length) lines.push("", profile.stats.map((stat) => stat.label + " " + stat.value).join(" · "));
    if (profile.error) lines.push("", "读取状态 " + profile.error);
    if (profile.activities?.length) {
      lines.push("", "**近期公开动态**", "");
      for (const activity of profile.activities) {
        lines.push(`- ${activity.date || "未标日期"} · ${activity.title} · ${activity.url}`);
      }
    }
    if (profile.note) lines.push("", "**核验笔记**", "", profile.note);
    lines.push("");
  }
  if (groups.length) {
    lines.push("## 公开互动分组", "");
    for (const group of groups) {
      lines.push("### " + group.name, "");
      for (const member of group.members) {
        lines.push(`- ${member.name} · ${platformLabel(member.platform)} · ${member.count} 次可见评论 · ${member.url || ""}`);
        for (const url of member.evidence || []) lines.push("  - " + url);
      }
      lines.push("");
    }
  }
  return { title, markdown: lines.join("\n").trim() + "\n" };
}
