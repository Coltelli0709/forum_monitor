export const platforms = [
  { id: "github", label: "GitHub", mark: "GH", tone: "graphite" },
  { id: "rednote", label: "小红书", mark: "红", tone: "rose" },
  { id: "douyin", label: "抖音", mark: "抖", tone: "violet" },
  { id: "weibo", label: "微博", mark: "微", tone: "amber" },
];

const hosts = {
  "github.com": "github", "xiaohongshu.com": "rednote", "douyin.com": "douyin", "weibo.com": "weibo", "weibo.cn": "weibo", "m.weibo.cn": "weibo",
};
const paths = {
  github: /^\/[a-z\d](?:[a-z\d-]{0,37}[a-z\d])?\/?$/i,
  rednote: /^\/user\/profile\/[\w-]{6,80}\/?$/,
  douyin: /^\/user\/[\w-]{4,150}\/?$/,
  weibo: /^\/(?:u\/\d+|n\/[^/]+|[\w]{4,50})\/?$/,
};

export function parseAccountLink(value) {
  let url;
  try { url = new URL(value.trim()); } catch { throw new Error("请输入完整的 HTTPS 主页链接"); }
  const host = url.hostname.replace(/^www\./, "");
  const platform = Object.hasOwn(hosts, host) && hosts[host];
  if (url.protocol !== "https:" || url.username || url.password || url.port || !platform || !paths[platform].test(url.pathname)) {
    throw new Error("请输入 GitHub、小红书、抖音或微博的 HTTPS 公开主页链接");
  }
  for (const key of [...url.searchParams.keys()]) {
    if (platform !== "rednote" || !["xsec_token", "xsec_source"].includes(key)) url.searchParams.delete(key);
  }
  url.hash = "";
  url.pathname = url.pathname.replace(/\/$/, "");
  if (platform === "github") {
    url.hostname = "github.com";
    url.pathname = url.pathname.toLowerCase();
  }
  const handle = decodeURIComponent(url.pathname.split("/").at(-1));
  return { id: url.href, url: url.href, platform, handle, name: handle, source: "手动添加" };
}

export function moveMember(groups, from, to, memberId) {
  const source = groups.find((group) => group.id === from);
  const target = groups.find((group) => group.id === to);
  if (!source || !target || source === target) return;
  const index = source.members.findIndex((member) => member.id === memberId);
  if (index >= 0) target.members.push(...source.members.splice(index, 1));
}

export function platformLabel(id) {
  return platforms.find((platform) => platform.id === id)?.label ?? id;
}
