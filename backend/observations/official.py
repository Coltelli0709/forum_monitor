"""Read dated official notices from an HTML section or published feed."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
import json
import re
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from backend.observations.web import Page, SourceError, public_url, same_site

DATE = re.compile(r"(?<!\d)(20\d{2})[年/.-](\d{1,2})[月/.-](\d{1,2})(?!\d)")
LINK_DATE = re.compile(r"(?:^|[/_-])t?(20\d{2})(\d{2})(\d{2})(?=[/_.-]|$)")
SIGNALS = {
    "投资与融资": ("投资", "增资", "融资", "出资", "资本开支", "认购"),
    "采购与项目": ("招标", "采购", "中标", "立项", "项目建设"),
    "合作与资产": ("战略合作", "签约", "并购", "资产转让", "股权转让", "战略协议"),
    "基金与授信": ("设立基金", "产业基金", "专项基金", "授信", "放款"),
}


@dataclass(frozen=True)
class Article:
    title: str
    url: str
    published: str = ""
    content: str = ""


def date_in(text: str, pattern=DATE) -> str:
    match = pattern.search(text or "")
    if match:
        try:
            return date(*map(int, match.groups())).isoformat()
        except ValueError:
            pass
    return ""


def html_text(text: str) -> str:
    return BeautifulSoup(text, "html.parser").get_text(" ", strip=True)


def structured_data(page):
    for script in page.select('script[type="application/ld+json"]'):
        try:
            pending = [json.loads(script.get_text())]
        except ValueError:
            continue
        while pending:
            value = pending.pop()
            if isinstance(value, dict):
                yield value
                pending.extend(reversed(list(value.values())))
            elif isinstance(value, list):
                pending.extend(reversed(value))


def feed_items(page: Page) -> list[tuple[Article, str]] | None:
    if "xml" not in page.content_type and not re.search(rb"<(?:rss|feed)(?:\s|>)", page.content[:1500]):
        return None
    if re.search(rb"<!\s*(?:doctype|entity)", page.content, re.I):
        raise SourceError("订阅源包含不支持的文档声明")
    try:
        tree = ElementTree.fromstring(page.content)
    except ElementTree.ParseError as exc:
        raise SourceError("未返回可解析的 RSS 或 Atom 订阅源") from exc
    for node in tree.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    if tree.tag not in {"rss", "feed"}:
        return None
    rows = []
    for item in (tree.findall("./channel/item") + tree.findall("./entry"))[:80]:
        title = html_text(item.findtext("title", ""))
        link = next((value.get("href") or value.text for value in item.findall("link")
                     if value.get("rel", "alternate") == "alternate"), "")
        try:
            url = public_url(urljoin(page.url, link)) if link else ""
        except SourceError:
            continue
        added = next((item.findtext(key) for key in ("pubDate", "published", "date", "updated") if item.findtext(key)), "")
        published = date_in(added)
        if added and not published:
            try:
                stamp = parsedate_to_datetime(added)
                published = (stamp + timedelta(hours=8)).date().isoformat() if stamp.utcoffset() == timedelta(0) else stamp.date().isoformat()
            except (ValueError, TypeError, OverflowError):
                pass
        body = next((item.findtext(key) for key in ("content", "encoded", "description", "summary") if item.findtext(key)), "")
        source = item.find("source")
        source_url = source.get("url", "") if source is not None else ""
        if title and url:
            rows.append((Article(title[:300], url, published, html_text(body)[:1600]), source_url))
    return rows


def anchors(page: Page):
    document = page.parse()
    for node in document.select("a[href]"):
        title = (node.get("title") or node.get_text(" ", strip=True)).strip()
        href = node["href"].strip()
        if not href or href.startswith("#") or not title:
            continue
        try:
            url = public_url(urljoin(page.url, href))
        except SourceError:
            continue
        if url != page.url and same_site(url, page.url):
            yield node, title, url


def _link_date(node, url: str) -> str:
    for container in (node, node.parent, node.parent.parent):
        if container is not node and len(container.find_all("a", href=True, limit=2)) > 1:
            break
        time = container.find("time")
        text = container.get_text(" ", strip=True)
        published = date_in(time.get("datetime", "")) if time else ""
        if not published and len(text) <= 350:
            published = date_in(text)
        if published:
            return published
    path = urlsplit(url).path
    return date_in(path) or date_in(path, LINK_DATE)


def _candidate_links(page: Page) -> list[Article]:
    articles: dict[str, Article] = {}
    for node, title, url in anchors(page):
        if len(title) < 7 or urlsplit(url).path.lower().endswith((".pdf", ".zip", ".xlsx", ".doc", ".docx")):
            continue
        published = _link_date(node, url)
        if published or len(title) >= 11:
            if url not in articles or published:
                articles[url] = Article(title[:300], url, published)
    return sorted(articles.values(), key=lambda row: bool(row.published), reverse=True)


def read_article(page: Page, candidate: Article) -> Article:
    document = page.parse()
    published = next((day for item in structured_data(document) if (day := date_in(str(item.get("datePublished", ""))))), "")
    for node in document.select('meta[property="article:published_time"], meta[name="pubdate" i], '
                                'meta[name="publishdate" i], meta[itemprop="datePublished"], time[datetime], '
                                'meta[name="ContentStartDate" i]'):
        published = published or date_in(node.get("content") or node.get("datetime"))
    published = published or candidate.published
    heading = document.select_one("article h1, main h1, h1")
    heading_text = heading.get_text(" ", strip=True) if heading else ""
    title = heading_text if len(heading_text) >= 7 else candidate.title
    article = document.select_one("article, [itemprop='articleBody'], .TRS_Editor, .article-content, .articleContent, .article-body, .article-text, .article_content, main")
    if not published and (article or heading):
        region = article or heading.parent
        published = date_in(region.get_text(" ", strip=True)[:240])
    if article:
        body = article.get_text("\n", strip=True)
    else:
        body = "\n".join(text for node in document.select("p")
                         if len(text := node.get_text(" ", strip=True)) >= 20)
    return Article(title[:300] or candidate.title, page.url, published, body[:12_000])


def signal_tags(article: Article) -> list[str]:
    text = f"{article.title}\n{article.content}"
    return [label for label, words in SIGNALS.items() if any(word in text for word in words)]


def scan_official(fetch, url: str, start: str, end: str) -> tuple[list[Article], str]:
    page = fetch(url)
    feed = feed_items(page)
    candidates = [row for row, _ in feed if same_site(row.url, page.url)] if feed is not None else _candidate_links(page)
    candidates = [row for row in candidates if not row.published or start <= row.published <= end][:24]

    def read(candidate):
        try:
            article = read_article(fetch(candidate.url), candidate)
            return article if article.content else candidate, False
        except SourceError:
            return candidate, True

    with ThreadPoolExecutor(max_workers=4) as pool:
        scanned = list(pool.map(read, candidates))
    rows = [article for article, _ in scanned if start <= article.published <= end]
    failed = sum(failed for _, failed in scanned)
    undated = sum(not row.published for row, _ in scanned)
    if not rows and feed is None:
        single = read_article(page, Article("官网公告", page.url))
        if start <= single.published <= end and single.content:
            rows.append(single)
    note = f"检查 {len(scanned)} 个详情链接，{undated} 个无明确日期，{failed} 个详情未读取"
    if feed is not None:
        note = "RSS / Atom · " + note
    if not candidates:
        note = "栏目或订阅源没有可扫描的候选链接；可换栏目或扩大日期范围"
    return rows, note
