"""Public executive discovery, indexed news sources and name-context pruning."""
from dataclasses import dataclass
from datetime import date, timedelta
import re
from urllib.parse import urlencode

from backend.observations.documents import is_pdf_link, pdf_text
from backend.observations.official import Article, LINK_DATE, anchors, attachment_links, date_in, feed_items, read_article, structured_data
from backend.observations.web import SourceError, same_site

SOURCES = {
    "official": ("公司官网", ""), "news": ("公开新闻", ""), "weibo": ("微博", "weibo.com"),
    "wechat": ("微信公众号", "mp.weixin.qq.com"), "tieba": ("百度贴吧", "tieba.baidu.com"),
    "xiaohongshu": ("小红书", "xiaohongshu.com"), "nga": ("NGA", "nga.cn"),
    "douyin": ("抖音", "douyin.com"), "qzone": ("QQ 空间", "qzone.qq.com"),
}
ROLE = re.compile(r"(?:副)?(?:董事长|董事長|总经理|總經理|总裁|總裁|行长|行長|理事长|理事長)|"
                  r"(?:独立非|獨立非|执行|執行|非执行|非執行)?董事|首席[\u4e00-\u9fff]{1,5}[官师師]|"
                  r"创始人|創始人|党委书记|黨委書記|高级副总裁|總監|总监|\bCEO\b|\bCFO\b|Chairman|President|Managing Director",
                  re.I)
NAME = re.compile(r"[\u3400-\u9fff·]{2,5}|[A-Za-z][A-Za-z .’'-]{3,58}")
HONORIFIC = re.compile(r"(?:先生|女士|博士|教授|先生\s+女士)$")
OTHER_AFFILIATION = re.compile(r"工作室|设计室|設計室|门店|門店|经纪公司|經紀公司|企业|企業|公司")
PARTY = re.compile(r"加盟|任职于|任職於|来自|來自|(?:担任|擔任|出任)[^，。；、]{0,12}(?:董事|经理|經理|总裁|總裁)|旗下")


@dataclass(frozen=True)
class Person:
    name: str
    role: str = ""
    company: str = ""
    url: str = ""
    evidence: str = "按输入关键词检索"


def name_value(text: str) -> str:
    clean = HONORIFIC.sub("", text.strip()).strip()
    if ROLE.search(clean) or clean in {"姓名", "职务", "董事会", "董事會", "领导班子", "領導班子", "管理团队", "官方网站"}:
        return ""
    return clean if NAME.fullmatch(clean) else ""


def unique_people(items: list[Person]) -> list[Person]:
    seen = {}
    for item in items:
        seen.setdefault((item.company.casefold(), item.name.casefold()), item)
    return list(seen.values())


def _parse_roster(page, company: str) -> list[Person]:
    document = page.parse()
    found = []

    def add(name, role):
        name = name_value(name)
        if name and ROLE.search(role):
            found.append(Person(name, role[:65], company, page.url, "官网管理资料"))

    for item in structured_data(document):
        if item.get("@type") == "Person":
            add(str(item.get("name", "")), str(item.get("jobTitle", "")))
    for row in document.select("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td", recursive=False)]
        if len(cells) >= 2:
            add(cells[0], cells[1])
    for node in document.select("h2, h3, h4, h5, strong, b, .name, .uname, [itemprop='name']"):
        title = node.get_text(" ", strip=True)
        parts = title.split(maxsplit=1)
        if len(parts) == 2 and ROLE.search(parts[1]):
            add(parts[0], parts[1])
        if not name_value(title):
            continue
        for block in (node.parent, node.parent.parent):
            adjacent = block.get_text(" ", strip=True)
            if len(adjacent) <= 550 and adjacent.startswith(title):
                tail = adjacent[len(title):].strip()
                role = ROLE.search(tail[:140])
                if role:
                    add(title, tail if len(tail) <= 24 else role.group())
                    break
    for node in document.select("li, p"):
        title = node.get_text(" ", strip=True)
        parts = re.split("[：:]", title, maxsplit=1)
        if len(parts) == 2 and ROLE.search(parts[0]) and len(parts[0]) <= 14 and len(parts[1]) <= 90:
            for name in re.split("[、，,]", parts[1]):
                add(name, parts[0])
    # Many Chinese sites format the name and its biography as two sibling blocks.
    nodes = document.select("p, dt, h2, h3, h4")
    for node, next_node in zip(nodes, nodes[1:]):
        title = node.get_text(" ", strip=True)
        if HONORIFIC.search(title) and name_value(title):
            role = ROLE.search(next_node.get_text(" ", strip=True)[:180])
            if role:
                add(title, role.group())
    return unique_people(found)


def _pdf_roster(retrieve, url: str, company: str) -> list[Person]:
    text = pdf_text(retrieve(url).content)
    pattern = re.compile(r"(?P<name>[\u3400-\u9fff]{2,4})\s*(?:先生|女士)[，,：:\s].{0,45}?(?P<role>" + ROLE.pattern + ")", re.I)
    found = [Person(match["name"], match["role"], company, url, "官网 PDF 职级线索 · 待核验")
             for match in pattern.finditer(text) if name_value(match["name"])]
    return unique_people(found)[:20]


def official_roster(fetch, url: str, company: str, *, retrieve_pdf=None) -> list[Person]:
    retrieve_pdf = retrieve_pdf or fetch
    if is_pdf_link(url):
        return _pdf_roster(retrieve_pdf, url, company)
    page = fetch(url)
    people = _parse_roster(page, company)
    if people:
        return people
    leader_links = list(dict.fromkeys(link for _, title, link in anchors(page)
                                     if re.search(r"高[级級]管理|高管[团團][队隊]|管理[团團][队隊]|[领領][导導]班子|董事[会會]|公司治理|Leadership|Management", title, re.I)))
    for link in leader_links[:2]:
        try:
            people.extend(_parse_roster(fetch(link), company))
        except SourceError:
            continue
    if not people:
        for link, _ in attachment_links(page)[:2]:
            try:
                people.extend(_pdf_roster(retrieve_pdf, link, company))
            except SourceError:
                continue
    return unique_people(people)


def search_index(fetch, phrase: str, source: str, start: str, end: str):
    _, host = SOURCES[source]
    phrase = " ".join(phrase.replace('"', " ").split())
    query = f'"{phrase}"' + (f" site:{host}" if host else "")
    urls = []
    if source == "news":
        urls.append("https://news.google.com/rss/search?" + urlencode({
            "q": f"{query} after:{date.fromisoformat(start) - timedelta(days=1)} before:{date.fromisoformat(end) + timedelta(days=1)}",
            "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans",
        }))
        urls.append("https://www.bing.com/news/search?" + urlencode({"q": query, "format": "rss", "setlang": "zh-Hans"}))
    urls.append("https://www.bing.com/search?" + urlencode({"q": query, "format": "rss", "setlang": "zh-Hans"}))
    errors = []
    for url in urls:
        try:
            rows = feed_items(fetch(url))
            if rows is None:
                raise SourceError("搜索服务未返回 RSS 或 Atom")
            if host:
                rows = [(row, origin) for row, origin in rows if same_site(row.url, "https://" + host)
                        or bool(origin and same_site(origin, "https://" + host))]
                expanded = []
                for index, (row, origin) in enumerate(rows):
                    day = row.published or date_in(row.url, LINK_DATE)
                    row = Article(row.title, row.url, day, row.content)
                    if index < 3 and not day and same_site(row.url, "https://" + host):
                        try:
                            candidate = read_article(fetch(row.url), row)
                            if candidate.published:
                                row = candidate
                        except SourceError:
                            pass
                    expanded.append((row, origin))
                rows = expanded
            if source == "news" and not any(row.published for row, _ in rows) and url != urls[-1]:
                continue
            return [(row, origin) for row, origin in rows if start <= row.published <= end], sum(not row.published for row, _ in rows)
        except SourceError as exc:
            errors.append(str(exc))
    raise SourceError("；".join(errors))


def people_from_news(rows, company: str) -> list[Person]:
    """Conservative fallback. Results retain the title and are marked unverified."""
    roles = ROLE.pattern
    pattern = re.compile(rf"(?P<role>{roles})[：:\s]*(?P<name>[\u3400-\u9fff]{{2,4}})(?:先生|女士|[，：:\s]|$)", re.I)
    appointment = re.compile(rf"(?P<name>[\u3400-\u9fff]{{2,4}})(?:获聘|担任|出任|任命为)(?P<role>{roles})", re.I)
    people = []
    for article, _ in rows:
        where = article.title.casefold().find(company.casefold())
        if where < 0:
            continue
        title = article.title[where + len(company):].lstrip(" ：:，,")
        match = pattern.match(title) or appointment.match(title)
        if match and (name := name_value(match["name"])):
            people.append(Person(name, match["role"], company, article.url, "公开报道线索 · 待核验"))
    return unique_people(people)


def context_reason(article, person: Person) -> str:
    text = f"{article.title}\n{article.content}".casefold()
    name = person.name.casefold()
    if name not in text:
        return "标题和摘要均未出现目标姓名"
    company = person.company.casefold()
    aliases = [company] if company else []
    shorter = re.sub(r"(?:股份)?有限(?:责任)?公司$", "", company)
    if shorter != company and len(shorter) >= 2:
        aliases.append(shorter)
    for match in re.finditer(re.escape(name), text):
        near = text[max(0, match.start() - 28):match.end() + 28]
        if any(alias in near for alias in aliases):
            return ""
    for match in re.finditer(re.escape(name), text):
        sentence = re.split(r"[。！？\n]", text[:match.start()])[-1][-20:] + name + re.split(r"[。！？\n]", text[match.end():])[0][:20]
        organization = OTHER_AFFILIATION.search(sentence)
        if organization and ("室" in organization.group() or PARTY.search(sentence)
                             or company and re.search(r"(?:公司|企业|企業)[^，、]{0,7}" + re.escape(name), sentence)):
            return "姓名附近出现其他单位或工作室，未见目标公司同现"
    return ""
