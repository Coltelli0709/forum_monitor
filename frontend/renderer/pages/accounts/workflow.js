import { platforms, sampleAccounts, sampleRelations } from "./demo-data.js";

const maxCandidates = 10;
const tokens = (value) => [...new Set(String(value || "").toLowerCase().trim().split(/[\s,，、;；]+/).filter(Boolean))];
export const clueKeys = ["alias", "interests", "organization", "field", "age", "education"];

export function rankSamples(query) {
  const fields = [
    { input: "alias", value: (row) => row.aliases + " " + row.handle + " " + row.name, weight: 60, label: "网名" },
    { input: "interests", value: (row) => row.tags, weight: 25, label: "兴趣" },
    { input: "organization", value: (row) => row.organization, weight: 10, label: "单位" },
    { input: "field", value: (row) => row.field, weight: 5, label: "行业" },
    { input: "age", value: (row) => row.age.replace("–", "-"), weight: 5, label: "年龄段" },
    { input: "education", value: (row) => row.education, weight: 5, label: "学历" },
  ].map((field) => ({ ...field, words: tokens(query[field.input]) })).filter((field) => field.words.length);
  const totalWeight = fields.reduce((sum, field) => sum + field.weight, 0);
  if (!totalWeight) return { candidates: [], pruned: [] };
  const scored = sampleAccounts.filter((row) => query.platforms.includes(row.platform)).map((row) => {
    let points = 0;
    const reasons = [];
    for (const field of fields) {
      const text = field.value(row).toLowerCase();
      const hits = field.words.filter((word) => text.includes(word));
      points += field.weight * hits.length / field.words.length;
      if (hits.length) reasons.push(field.label + "匹配");
    }
    return { ...row, score: Math.round(points / totalWeight * 100), reasons };
  }).sort((a, b) => b.score - a.score);
  const candidates = scored.filter((row) => row.score > 0).slice(0, maxCandidates);
  const included = new Set(candidates.map((row) => row.id));
  const pruned = scored.filter((row) => !included.has(row.id)).map((row) => ({
    title: row.name, source: platformLabel(row.platform),
    reason: row.score ? "匹配排名超出前 10 名" : "未匹配任何输入线索",
    captured: { handle: row.handle, score: row.score, matches: row.reasons, source: "示例数据" },
  }));
  return { candidates, pruned };
}

const acceptedDomains = {
  "github.com": "github", "www.github.com": "github", "www.xiaohongshu.com": "rednote", "xiaohongshu.com": "rednote",
  "www.douyin.com": "douyin", "douyin.com": "douyin", "weibo.com": "weibo", "www.weibo.com": "weibo",
};

export function parseAccountLink(value) {
  let url;
  try { url = new URL(value.trim()); } catch { throw new Error("请输入完整的 HTTPS 主页链接"); }
  const platform = Object.hasOwn(acceptedDomains, url.hostname) && acceptedDomains[url.hostname];
  const paths = url.pathname.split("/").filter(Boolean);
  const githubProfile = paths.length === 1 && /^[a-z\d](?:[a-z\d-]{0,37}[a-z\d])?$/i.test(paths[0]);
  const isProfile = platform === "github" ? githubProfile
    : platform === "rednote" ? paths.length === 3 && paths[0] === "user" && paths[1] === "profile"
    : platform === "douyin" ? paths.length === 2 && paths[0] === "user"
    : paths.length === 1 || paths.length === 2 && ["u", "n"].includes(paths[0]);
  if (url.protocol !== "https:" || url.username || url.password || url.port || !platform || !isProfile) {
    throw new Error("请输入 GitHub、小红书、抖音或微博的 HTTPS 个人主页链接");
  }
  const handle = decodeURIComponent(paths.at(-1));
  url.search = "";
  url.hash = "";
  url.pathname = "/" + paths.join("/");
  if (platform === "github") {
    url.hostname = "github.com";
    url.pathname = "/" + handle.toLowerCase();
  }
  return { id: url.href, url: url.href, platform, handle, name: handle, source: "手动添加" };
}

export function organizeSampleRelations(profiles) {
  const peers = sampleRelations.map((peer) => ({
    ...peer, count: profiles.reduce((sum, profile) => sum + (peer.sources[profile.id] || 0), 0),
  }));
  const matches = peers.filter((peer) => peer.count >= 5).sort((a, b) => b.count - a.count);
  const groups = new Map();
  for (const peer of matches) {
    if (!groups.has(peer.cluster)) {
      groups.set(peer.cluster, { id: peer.cluster, name: "周边 " + (groups.size + 1), members: [] });
    }
    groups.get(peer.cluster).members.push(peer);
  }
  const pruned = peers.filter((peer) => peer.count > 0 && peer.count < 5).map((peer) => ({
    title: peer.name, source: platformLabel(peer.platform), reason: "示例互动次数不足 5 次",
    captured: { handle: peer.handle, count: peer.count, source: "示例数据" },
  }));
  return { groups: [...groups.values()], pruned };
}

export function moveMember(groups, from, to, memberId) {
  const source = groups.find((group) => group.id === from);
  const target = groups.find((group) => group.id === to);
  if (!source || !target || source === target) return;
  const index = source.members.findIndex((member) => member.id === memberId);
  if (index >= 0) target.members.push(...source.members.splice(index, 1));
}

export function groupLabel(order) {
  return "周边 " + order;
}

export function platformLabel(id) {
  return platforms.find((platform) => platform.id === id)?.label ?? id;
}
