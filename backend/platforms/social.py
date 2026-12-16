"""Read public social pages from their links and visible web markup."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit, urlunsplit

from backend.core.jobs import Cancellation
from backend.observations.official import date_in, feed_items, structured_data
from backend.observations.web import SourceError, fetch, public_url, same_site
from backend.platforms.rendered import render_page

LABELS = {"rednote": "小红书", "douyin": "抖音", "weibo": "微博", "qzone": "QQ 空间"}
ROOTS = {"rednote": "xiaohongshu.com", "douyin": "douyin.com", "weibo": "weibo.com", "qzone": "qzone.qq.com"}
PROFILE = {
    "rednote": r"/user/profile/[a-zA-Z\d_-]{6,80}/?",
    "douyin": r"/user/[a-zA-Z\d_-]{4,150}/?",
    "weibo": r"/(?:u/\d+|n/[^/]+|[a-zA-Z\d_]{4,50})/?",
    "qzone": r"/\d{5,12}(?:/main)?/?",
}
ENTRY = {
    "rednote": r"/(?:explore|discovery/item|search_result)/[a-fA-F\d]{16,32}/?",
    "douyin": r"/(?:video|note)/\d+/?",
    "weibo": r"/(?:status/[a-zA-Z\d]+|detail/\d+|\d+/[a-zA-Z\d]{5,})/?",
    "qzone": r"/(?:\d{5,12}/(?:blog|photo|mood)/[^/]+|mqzone/(?:blog|mood|photo)(?:/[^/]+)?)/*",
}
BLOCKED = re.compile(r"(?:当前网络存在风险|安全限制|验证码中间页|请先登录|登录后查看|登录后继续|仅好友可见|没有访问权限|空间主人设置了权限|安全验证|访问验证|访问过于频繁|captcha)", re.I)
RESERVED_WEIBO = {"login", "signup", "about", "search", "home", "hot", "index", "explore", "discover", "logout", "help", "detail", "status", "tv"}


def social_url(value: str, platform: str, kind: str) -> str:
    url = public_url(value)
    parts = urlsplit(url)
    root = ROOTS.get(platform, "")
    valid_host = root and same_site(url, "https://" + root)
    valid_host = valid_host or (platform == "weibo" and same_site(url, "https://weibo.cn"))
    pattern = PROFILE[platform] if kind == "profile" else ENTRY[platform]
    if parts.scheme != "https" or not valid_host or not re.fullmatch(pattern, parts.path):
        raise SourceError(f"请填写{LABELS[platform]}公开{'主页' if kind == 'profile' else '内容'}链接")
    if platform == "weibo" and parts.path.strip("/").casefold() in RESERVED_WEIBO:
        raise SourceError("此链接不是微博公开主页")
    if platform == "qzone" and kind == "entry" and not re.search(r"\d", parts.path + parts.query):
        raise SourceError("QQ 空间内容链接缺少条目标识")
    if platform == "rednote" and kind == "entry" and parts.path.startswith("/search_result/"):
        parts = parts._replace(path=parts.path.replace("/search_result/", "/explore/", 1))
    query = parse_qs(parts.query)
    keep = ("xsec_token", "xsec_source") if platform == "rednote" else ("uin", "blogid", "tid", "albumid") if platform == "qzone" else ()
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), urlencode({key: query[key][0] for key in keep if query.get(key)}), ""))


def _text(document, selector):
    node = document.select_one(selector)
    return node.get_text(" ", strip=True) if node else ""


def _meta(document, *keys):
    for key in keys:
        node = document.select_one(f'meta[property="{key}"], meta[name="{key}"]')
        if node and node.get("content", "").strip():
            return node["content"].strip()
    return ""


def _url_id(url):
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]


def _date(value: str) -> str:
    result = date_in(value)
    if result:
        return result
    now = datetime.now()
    if "昨天" in value:
        return (now - timedelta(days=1)).date().isoformat()
    if re.search(r"今天|刚刚|\d+\s*(分钟前|小时前)", value):
        return now.date().isoformat()
    found = re.search(r"(?<!\d)(\d{1,2})月(\d{1,2})日", value)
    if found:
        try:
            day = now.replace(month=int(found[1]), day=int(found[2])).date()
            return day.replace(year=day.year - 1).isoformat() if day > now.date() else day.isoformat()
        except ValueError:
            pass
    return ""


@dataclass(frozen=True)
class Link:
    url: str
    title: str = ""
    date: str = ""
    kind: str = ""


def links(page, platform, kind) -> list[Link]:
    found = {}
    for node in page.parse().select("a[href]"):
        raw = urljoin(page.url, node["href"])
        try:
            url = social_url(raw, platform, kind)
        except SourceError:
            continue
        container = node.parent
        if any(re.search(r"(?:recommend|related|sidebar)", " ".join(parent.get("class", [])), re.I)
               for parent in list(node.parents)[:5]):
            continue
        title = node.get("aria-label") or node.get("title") or node.get_text(" ", strip=True)
        image = node.select_one("img[alt]")
        if not title and image:
            title = image["alt"]
        time = container.select_one("time, [date], .date, .time, [class*='publish-time']")
        stamp = time.get("datetime") or time.get("date") or time.get_text(" ", strip=True) if time else ""
        item_kind = "video" if node.select_one("video, [class*='play-icon']") or "/video/" in url else ""
        identity = urlsplit(url).path if platform != "qzone" else url
        if identity not in found or not found[identity].title and title:
            found[identity] = Link(url, title[:300], _date(stamp), item_kind)
    return list(found.values())


def access_note(page) -> str:
    parsed = page.parse()
    title = _text(parsed, "title")
    snippet = (title + " " + parsed.get_text(" ", strip=True)[:700]).strip()
    match = BLOCKED.search(snippet)
    if match:
        return "站点提示" + match.group()
    if re.search(r"/(?:login|passport|verify|newlogin|website-login)(?:[/\?#]|$)", page.url):
        return "站点要求登录或验证"
    return "公开页面没有可读取的对应内容"


def _authenticated_page(url, selector, useful, cancel, cookies, activate_label, usable_partial):
    page = render_page(url, selector, cancel, cookies=cookies, activate_label=activate_label)
    if useful(page) or usable_partial and usable_partial(page):
        return page
    raise SourceError(access_note(page))


def load_social(url, selector, useful, token=None, cookies=None, activate_label="", usable_partial=None):
    cancel = token or Cancellation()
    page = None
    partial = None
    if cookies:
        return _authenticated_page(url, selector, useful, cancel, cookies, activate_label, usable_partial)
    try:
        page = cancel.wrap(fetch)(url)
        if useful(page):
            return page
        if usable_partial and usable_partial(page):
            partial = page
    except SourceError as exc:
        if any(code in str(exc) for code in ("HTTP 401", "HTTP 429")) and not cookies:
            raise
    try:
        result = render_page(url, selector, cancel, cookies=cookies, activate_label=activate_label)
        if useful(result) or usable_partial and usable_partial(result):
            return result
        raise SourceError(access_note(result))
    except SourceError:
        if partial is not None:
            return partial
        if page is not None and BLOCKED.search(access_note(page)):
            raise SourceError(access_note(page)) from None
        raise


def indexed_links(phrase, platform, kind, token):
    query = f'"{phrase.replace(chr(34), " ")}" site:{ROOTS[platform]}'
    if kind == "profile" and platform in {"rednote", "douyin"}:
        query += " inurl:" + ("profile" if platform == "rednote" else "user")
    url = "https://www.bing.com/search?" + urlencode({"q": query, "format": "rss", "setlang": "zh-Hans"})
    rows = []
    for article, _ in feed_items(token.wrap(fetch)(url)) or []:
        try:
            target = social_url(article.url, platform, kind)
        except SourceError:
            continue
        rows.append(Link(target, article.title, article.published))
    return rows


def search_url(platform, phrase, kind):
    encoded = quote(phrase, safe="")
    if platform == "rednote":
        return f"https://www.xiaohongshu.com/search_result?keyword={encoded}&source=web_explore_feed"
    if platform == "douyin":
        return f"https://www.douyin.com/search/{encoded}?type=user"
    if platform == "weibo":
        return f"https://s.weibo.com/user?q={encoded}"
    raise SourceError("该平台需要公开来源链接")


def candidate_links(phrase, platform, kind, token, cookies=None):
    errors = []
    try:
        source = search_url(platform, phrase, kind)
        page = load_social(source, ("a[href*='/user/'], a[href*='/u/'], a[href*='/n/']" if kind == "profile"
                                   else "a[href*='/explore/'], a[href*='/discovery/item/'], a[href*='/search_result/']"),
                           lambda page: bool(links(page, platform, kind)), token, cookies,
                           activate_label="用户" if kind == "profile" and platform == "rednote" else "")
        found = links(page, platform, kind)
        if found:
            return found, "站点公开搜索"
    except SourceError as exc:
        errors.append(str(exc))
    try:
        found = indexed_links(phrase, platform, kind, token)
        if found:
            return found, "公开网页索引"
    except SourceError as exc:
        errors.append(str(exc))
    return [], "；".join(dict.fromkeys(errors)) or "未找到公开结果"


def profile_data(page, platform) -> dict:
    try:
        social_url(page.url, platform, "profile")
    except SourceError:
        return {}
    document = page.parse()
    schema = next((row for row in structured_data(document) if row.get("@type") in ("Person", "Organization")), {})
    name = (_text(document, ".user-name, .nickname, .ProfileHeader_name, .pf_username,.P_name, [data-e2e='user-title']")
            or str(schema.get("name") or "") or _meta(document, "og:title"))
    name = re.sub(r"\s*(?:的主页|的个人主页|的微博)?\s*[-_|｜]\s*(?:小红书|抖音|微博).*$", "", name).removesuffix("的微博").strip()
    bio = (_text(document, ".user-desc, .pf_intro, .bio, [data-e2e='user-desc']") or str(schema.get("description") or "")
           or _meta(document, "og:description", "description"))
    stats = []
    for label in ("关注", "粉丝", "获赞", "微博", "作品"):
        for token in document.find_all(string=lambda value: value and value.strip() == label, limit=12):
            value = token.parent.parent.get_text(" ", strip=True)
            match = re.search(r"(?:^|\s)([\d.万亿wW,]+)\s*" + label + r"\s*$|^" + label + r"\s*([\d.万亿wW,]+)$", value)
            if match:
                stats.append({"label": label, "value": match[1] or match[2]})
                break
    if not name or name in {"微博", "抖音", "小红书", "登录", "QQ空间"} or BLOCKED.search(name):
        return {}
    return {"name": name[:160], "bio": bio[:1000], "stats": stats, "handle": _url_id(page.url)}


def entry_data(page, platform) -> dict:
    try:
        social_url(page.url, platform, "entry")
    except SourceError:
        return {}
    document = page.parse()
    schema = next((row for row in structured_data(document) if row.get("@type") in ("Article", "SocialMediaPosting", "VideoObject", "NewsArticle")), {})
    title = (_text(document, "#detail-title, .blog_tit, article h1, [data-e2e='video-desc']")
             or str(schema.get("headline") or schema.get("name") or "") or _meta(document, "og:title"))
    article = document.select_one("#detail-desc, .note-content, .WB_text, .blog_content, #blogDetailDiv, #blog_detail, .f-info, .shuoshuo-content, [itemprop='articleBody'], article")
    content = (article.get_text("\n", strip=True) if article else "") or str(schema.get("articleBody") or "") or _meta(document, "og:description")
    if BLOCKED.search(title) or not content or content == _meta(document, "description") and len(content) < 10:
        return {}
    if title in {"小红书", "抖音", "微博", "QQ空间"}:
        return {}
    author = _text(document, ".author-wrapper .name, .author .name, .WB_info a, [rel='author']")
    author_value = schema.get("author")
    if not author and isinstance(author_value, dict):
        author = str(author_value.get("name") or "")
    time = document.select_one("time, .publish-date, .date, .WB_from a[title]")
    stamp = time.get("datetime") or time.get("title") or time.get_text(" ", strip=True) if time else ""
    date = _date(str(schema.get("datePublished") or schema.get("uploadDate") or _meta(document, "article:published_time") or stamp))
    images = []
    image_tags = document.select('meta[property="og:image"]') + (article.select("img") if article else [])
    if platform == "rednote":
        image_tags.extend(document.select("#noteContainer .swiper-slide img, .note-slider-img, .note-image img"))
    for node in image_tags[:18]:
        raw = node.get("content") or node.get("data-src") or node.get("src") or ""
        try:
            image = public_url(urljoin(page.url, raw)) if raw else ""
        except SourceError:
            continue
        if image and image not in images:
            images.append(image)
    reply_nodes = document.select(".comment-item .content, .comment-item .comment-content, .WB_repeat .WB_text, "
                                  ".comments-content, [data-e2e='comment-item']")[:30]
    replies = [node.get_text(" ", strip=True)[:800] for node in reply_nodes]
    kind = "video" if "/video/" in page.url or schema.get("@type") == "VideoObject" or document.select_one(".note-content video, #noteContainer video") else "photo" if images else ""
    return {"title": (title or content.splitlines()[0])[:250], "content": content[:12000], "author": author[:100],
            "date": date, "images": images, "replies": [reply for reply in replies if reply], "kind": kind,
            "has_article_body": article is not None}
