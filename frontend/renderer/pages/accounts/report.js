import { platformLabel } from "./workflow.js";

export function buildReport({ mode, query, profiles, groups }) {
  const title = mode === "demo" ? "账号整理示例报告" : "账号资料报告";
  const lines = ["# " + title, "", "生成时间 " + new Date().toLocaleString("zh-CN"), ""];
  if (mode === "demo") {
    lines.push("本报告使用虚构账号与示例互动数据。匹配度表示线索重合程度。", "", "## 筛选线索", "");
    for (const [key, label] of [["alias", "曾用网名"], ["interests", "兴趣"], ["organization", "单位"], ["field", "行业"], ["age", "年龄段"], ["education", "学历"]]) {
      if (query[key].trim()) lines.push("- " + label + "　" + query[key].trim());
    }
    lines.push("- 平台　" + query.platforms.map(platformLabel).join("、"), "");
  }
  lines.push("## 已核验账号", "");
  for (const profile of profiles) {
    lines.push("### " + profile.name + " · " + platformLabel(profile.platform), "", "- 账号 @" + profile.handle);
    lines.push("- 来源 " + (profile.source ?? "手动添加"));
    if (profile.url) lines.push("- 主页 " + profile.url);
    if (profile.score != null) lines.push("- 示例匹配度 " + profile.score + "%");
    if (profile.bio) lines.push("", profile.bio);
    if (profile.stats?.length) lines.push("", profile.stats.map((stat) => stat.label + " " + stat.value).join(" · "));
    if (profile.note) lines.push("", "**核验笔记**", "", profile.note);
    lines.push("");
  }
  if (groups.length) {
    lines.push("## 示例关系分组", "");
    for (const group of groups) {
      lines.push("### " + group.name, "");
      for (const member of group.members) {
        lines.push("- " + member.name + " · " + platformLabel(member.platform) + " · " + member.count + " 次示例互动");
      }
      lines.push("");
    }
  }
  return { title, markdown: lines.join("\n").trim() + "\n" };
}
