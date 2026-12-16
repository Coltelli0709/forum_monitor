"""Look up public account candidates, profiles, and visible interactions."""
from collections import defaultdict
from datetime import date, timedelta
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import requests

from backend.accounts.github import HANDLE, ProfileLookupError, read_public_profile
from backend.cleaning.archive import PrunedArchive
from backend.core.io_utils import write_text
from backend.observations.web import SourceError
from backend.platforms.social import LABELS, candidate_links, entry_data, links, load_social, profile_data, social_url
from backend.platforms.social_topic import cookies_for

PLATFORMS = {"github": "GitHub", **{key: LABELS[key] for key in ("rednote", "douyin", "weibo")}}


def validated_profile(platform, url):
    if platform == "github":
        parsed = urlsplit(url)
        handle = parsed.path.strip("/")
        if parsed.scheme == "https" and parsed.netloc.lower() in {"github.com", "www.github.com"} and HANDLE.fullmatch(handle):
            return f"https://github.com/{handle.lower()}"
        raise SourceError("请填写完整的 GitHub 公开主页链接")
    return social_url(url, platform, "profile")


def github_json(path, token, params=None):
    token.check()
    try:
        response = requests.get("https://api.github.com" + path, params=params,
                                headers={"Accept": "application/vnd.github+json"}, timeout=(4, 7), allow_redirects=False)
        token.check()
        if not response.ok or response.is_redirect:
            raise SourceError(f"GitHub 返回 HTTP {response.status_code}")
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        raise SourceError("GitHub 公开接口暂时不可读") from exc


def _identity(url):
    parts = urlsplit(url)
    return parts.hostname.removeprefix("www.") + parts.path.rstrip("/")


def _row(platform, url, name, source):
    handle = urlsplit(url).path.rsplit("/", 1)[-1]
    return {"id": url, "platform": platform, "url": url, "name": name or handle, "handle": handle, "source": source}


def _activity_line(activity):
    return f"- {activity.get('date') or '未标日期'} · {activity['title'].replace(chr(10), ' ')} · {activity['url']}"


class PublicAccounts:
    def __init__(self, settings):
        self.settings = settings

    def _save(self, folder, title, sections):
        path = self.settings.storage_root_path() / "accounts" / folder / (uuid4().hex[:12] + ".md")
        write_text(path, f"# {title}\n\n" + "\n".join(sections).rstrip() + "\n")
        return str(path)

    def search(self, query, token):
        phrase = query["keyword"].strip()
        if not phrase:
            raise ValueError("请填写公开账号名称或关键词")

        def search_one(platform):
            label = PLATFORMS[platform]
            try:
                if platform == "github":
                    data = github_json("/search/users", token, {"q": phrase, "per_page": 15})
                    found = [_row(platform, validated_profile(platform, item["html_url"]), item["login"], "GitHub 公开搜索")
                             for item in data.get("items", []) if item.get("html_url") and item.get("login")]
                    note = "GitHub 公开搜索"
                else:
                    links_found, note = candidate_links(phrase, platform, "profile", token, cookies_for(self.settings, platform))
                    found = [_row(platform, item.url, item.title, note) for item in links_found[:20]]
                return {"name": label, "message": note, "count": len(found)}, found
            except SourceError as exc:
                return {"name": label, "message": str(exc), "count": 0}, []

        archive = PrunedArchive(self.settings.storage_root_path(), self.settings.load())
        matches = {}
        states = []
        for state, found in token.map(search_one, dict.fromkeys(query["platforms"]), 4):
            states.append(state)
            for row in found:
                name = (row["name"] + " " + row["handle"]).casefold()
                term = phrase.casefold()
                score = 100 if term in {row["name"].casefold(), row["handle"].casefold()} else 75 if term in name else 35
                row.update(score=score, reasons=["名称一致" if score == 100 else "包含关键词" if score == 75 else "平台返回候选"])
                matches.setdefault(_identity(row["url"]), row)
        token.check()
        ranked = sorted(matches.values(), key=lambda row: row["score"], reverse=True)
        for row in ranked[10:]:
            archive.save("accounts", PLATFORMS[row["platform"]], row["name"], row["url"], reason="匹配排名超出前 10 名",
                         stage="公开账号检索", captured=row)
        chosen = ranked[:10]
        lines = [f"- {row['name']} · {PLATFORMS[row['platform']]} · {row['url']}" for row in chosen]
        lines.extend(["", "## 来源状态", "", *(f"- {source['name']} · {source['count']} 条 · {source['message']}" for source in states)])
        return {"kind": "search", "items": chosen, "sources": states, "path": self._save("searches", "公开账号候选", lines)}

    def _read(self, row, days, token):
        platform = row["platform"]
        url = validated_profile(platform, row["url"])
        token.check()
        if platform == "github":
            result = token.wrap(read_public_profile)(url.split("/")[-1])
            activities = []
            try:
                events = github_json(f"/users/{result['handle']}/events/public", token, {"per_page": 20})
                for event in events:
                    repo = (event.get("repo") or {}).get("name", "")
                    if repo and event.get("type"):
                        activities.append({"title": event["type"].removesuffix("Event") + " · " + repo,
                                           "url": f"https://github.com/{repo}", "date": event.get("created_at", "")[:10]})
            except SourceError as exc:
                result["activity_note"] = str(exc)
        else:
            cookies = cookies_for(self.settings, platform)
            entry_selector = {
                "rednote": "a[href*='/explore/'], a[href*='/discovery/item/']",
                "douyin": "a[href*='/video/'], a[href*='/note/']",
                "weibo": "a[href*='/status/'], a[href*='/detail/'], .WB_cardwrap article",
            }[platform]

            def public_profile(page):
                return bool(profile_data(page, platform))

            page = load_social(url, entry_selector, lambda page: public_profile(page) and bool(links(page, platform, "entry")),
                               token, cookies, usable_partial=public_profile)
            result = profile_data(page, platform)
            result.update(url=url, source=f"{PLATFORMS[platform]}公开主页")
            activities = []
            for item in links(page, platform, "entry")[:8]:
                token.check()
                details = {}
                if not item.date or not item.title:
                    try:
                        detail_page = load_social(item.url, "article, #detail-desc, .WB_text, [data-e2e='video-desc']",
                                                  lambda page: bool(entry_data(page, platform)), token, cookies)
                        details = entry_data(detail_page, platform)
                    except SourceError:
                        pass
                title = details.get("title") or item.title
                if title:
                    activities.append({"title": title, "url": item.url, "date": details.get("date") or item.date,
                                       "content": details.get("content", "")[:600]})
        since = (date.today() - timedelta(days=days - 1)).isoformat()
        result["activities"] = [entry for entry in activities if not entry["date"] or entry["date"] >= since][:15]
        result["activity_note"] = result.get("activity_note") or ("部分动态未公开发布日期" if any(
            not entry["date"] for entry in result["activities"]) else "" if result["activities"] else "页面未公开可读取的近期动态")
        return result

    def profiles(self, query, token):
        def lookup(row):
            try:
                return {**row, **self._read(row, query["days"], token), "status": "ready"}
            except (SourceError, ProfileLookupError, ValueError) as exc:
                return {**row, "status": "error", "error": str(exc)}

        rows = list(token.map(lookup, query["profiles"], 3))
        token.check()
        markdown = []
        for row in rows:
            markdown.extend([f"## {row.get('name') or row['url']}", "", row["url"], ""])
            if row.get("error"):
                markdown.extend([row["error"], ""])
                continue
            markdown.extend([row.get("bio", ""), "", " · ".join(f"{item['label']} {item['value']}" for item in row.get("stats", [])), ""])
            for activity in row.get("activities", []):
                markdown.append(_activity_line(activity))
                if activity.get("content"):
                    markdown.append("\n  " + " ".join(activity["content"].split()) + "\n")
            if row.get("activity_note"):
                markdown.extend(["", row["activity_note"]])
            markdown.append("")
        return {"kind": "profiles", "items": rows, "path": self._save("profiles", "公开主页与近期动态", markdown)}

    def relations(self, query, token):
        def interactions(row):
            platform = row["platform"]
            if platform == "github":
                return row, [], "GitHub 当前提供公开事件列表"
            cookies = cookies_for(self.settings, platform)
            observed = defaultdict(list)
            for activity in row.get("activities", [])[:4]:
                try:
                    url = social_url(activity.get("url", ""), platform, "entry")
                    page = load_social(url, ".comment-item, .WB_repeat, article", lambda page: bool(
                        page.parse().select_one(".comment-item, .WB_repeat, [data-e2e='comment-item']")), token, cookies)
                except SourceError:
                    continue
                for node in page.parse().select(".comment-item, .WB_repeat .list_li, [data-e2e='comment-item']")[:30]:
                    anchor = node.select_one(".author a[href], .user a[href], .WB_text a[href], a[href*='/user/'], a[href*='/u/']")
                    if not anchor:
                        continue
                    try:
                        target = social_url(urljoin(page.url, anchor["href"]), platform, "profile")
                    except SourceError:
                        continue
                    if _identity(target) != _identity(row["url"]):
                        observed[target].append((anchor.get_text(" ", strip=True), url))
            items = [{**_row(platform, target, evidence[0][0], "公开评论"), "count": len(evidence),
                      "note": "公开评论", "evidence": list(dict.fromkeys(url for _, url in evidence))}
                     for target, evidence in observed.items()]
            return row, items, "来自页面可见评论" if items else "没有可读取的带主页链接的公开评论"

        sources = []
        groups = []
        archive = PrunedArchive(self.settings.storage_root_path(), self.settings.load())
        for row, peers, message in token.map(interactions, query["profiles"], 3):
            token.check()
            sources.append({"name": row.get("name") or row["url"], "message": message, "count": len(peers)})
            retained = []
            for peer in sorted(peers, key=lambda item: item["count"], reverse=True):
                if peer["count"] < 2:
                    archive.save("accounts", PLATFORMS[peer["platform"]], peer["name"], peer["url"],
                                 reason="可见评论少于 2 次", stage="公开互动筛选", captured=peer)
                else:
                    retained.append(peer)
            if retained:
                groups.append({"id": "relation-" + str(len(groups) + 1), "name": row.get("name") or "公开评论",
                               "members": retained})
        markdown = []
        for group in groups:
            markdown.extend([f"## {group['name']}", ""])
            for peer in group["members"]:
                markdown.append(f"- {peer['name']} · {peer['count']} 条评论 · {peer['url']}")
                markdown.extend("  - " + url for url in peer["evidence"])
            markdown.append("")
        markdown.extend(f"- {source['name']} · {source['message']}" for source in sources)
        return {"kind": "relations", "groups": groups, "sources": sources, "path": self._save("relations", "公开互动", markdown)}
