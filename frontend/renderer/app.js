import { mountAccounts } from "./pages/accounts/controller.js";
import { mountTopics } from "./pages/topics/controller.js";
import { mountAppearance } from "./pages/settings/appearance.js";
import { mountPruningSettings } from "./pages/settings/pruning.js";
import { mountObservations } from "./pages/observations/controller.js";
import { mountResearch } from "./pages/research/controller.js";
import { mountPruned } from "./pages/pruned/controller.js";

const sections = {
  topics: { title: "监视模式", description: "按话题采集论坛正文、回复和图片文字。" },
  accounts: { title: "视奸模式", description: "浏览候选账号、核验主页资料并整理调查报告。" },
  funds: { title: "大型集体资金意向观察", description: "按单位体量、行业和性质，查看官网近期发布的公告与新闻。" },
  people: { title: "人员观察", description: "查找公司高职级人员及各平台公开的近期资讯。" },
  research: { title: "研究看板", description: "从本地采集库观察产品讨论、单位公告和人事线索。" },
  pruned: { title: "剪枝记录", description: "复核各模式中被规则筛掉的内容。" },
  settings: { title: "设置", description: "调整配色、字号、组件外观和剪枝留存方式。" },
};
const workspace = document.querySelector("#workspace");
const nav = document.querySelector("#mode-nav");
const refreshPruned = mountPruned(document.querySelector("#pruned-page"));

function showMode() {
  const route = location.hash.slice(1);
  const key = Object.hasOwn(sections, route) ? route : "topics";
  const section = sections[key];
  document.querySelector("#page-title").textContent = section.title;
  document.querySelector("#page-description").textContent = section.description;
  document.title = `${section.title} · Monitor`;
  for (const link of nav.querySelectorAll("a")) {
    if (link.hash === "#" + key) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  for (const panel of workspace.querySelectorAll(":scope > [data-mode]")) {
    panel.hidden = panel.dataset.mode !== key;
  }
  if (key === "pruned") refreshPruned();
  window.scrollTo(0, 0);
}

window.addEventListener("hashchange", showMode);
showMode();
mountTopics();
mountAccounts(document.querySelector("#accounts-page"));
mountObservations();
mountResearch(document.querySelector("#research-page"));
mountAppearance(document.querySelector("#appearance-form"));
mountPruningSettings(document.querySelector("#pruning-settings"));
