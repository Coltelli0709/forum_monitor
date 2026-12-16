"""NGA 响应解析：JSON 接口（__output=11）为主，HTML 解析兜底。

NGA 接口结构可能调整，这里的解析尽量宽松：
- 帖子列表可能位于 data.__T / data.threads / data 本身；
- 帖子内容（楼主 + 回复）可能位于 data.__R（dict 或 list）；
- 字段名兼容多种别名，缺少时保持默认值。
"""
from __future__ import annotations

import html
from datetime import datetime
import re
from typing import Any, Iterable
from urllib.parse import parse_qs, urlsplit

_IMAGE_PATH = re.compile(r"(?:https?://|//|\./|/attachments/|mon_)[^\s\t<>\"']+?\.(?:jpe?g|png|gif|webp|bmp)(?:\?[^\s\t<>\"']*)?", re.I)


class NgaError(RuntimeError):
    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.code = code


ACCESS_NOTICES = {"访客不能直接访问": "guest_direct_denied", "未登录": "not_logged_in"}


def access_error_code(text: str) -> str | None:
    return next((code for notice, code in ACCESS_NOTICES.items() if notice in text), None)


def html_access_notice(text: str) -> str:
    match = re.search(r"<title\b[^>]*>(.*?)</title\s*>", text, re.I | re.S)
    title = html.unescape(match[1]).strip() if match else ""
    return title if title in ACCESS_NOTICES else ""


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def coerce_author(entry: Any) -> str:
    """从帖子/主题条目里提取作者名，兼容 author 为对象或字符串。"""
    if not isinstance(entry, dict):
        return ""
    author = entry.get("author")
    if isinstance(author, dict):
        name = author.get("name") or author.get("nickname") or author.get("username") or author.get("uid")
        if name:
            return str(name).strip()
    elif isinstance(author, str) and author.strip():
        return author.strip()
    for key in ("author_name", "username", "poster", "nickname"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def coerce_authorid(entry: Any) -> str:
    if not isinstance(entry, dict):
        return ""
    author = entry.get("author")
    if isinstance(author, dict) and author.get("uid") not in (None, ""):
        return str(author.get("uid"))
    for key in ("authorid", "uid"):
        value = entry.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def raise_if_nga_error(payload: Any) -> None:
    """检查 NGA JSON 响应里的错误结构并抛出 NgaError。"""
    if not isinstance(payload, dict):
        raise NgaError("响应不是 JSON 对象")

    err = payload.get("error")
    if isinstance(err, list) and err:
        parts: list[str] = []
        for item in err:
            if isinstance(item, dict):
                parts.extend(str(v) for v in item.values() if v not in (None, ""))
            elif item:
                parts.append(str(item))
        message = "；".join(p for p in parts if p) or "NGA 返回错误"
        raise NgaError(f"NGA 返回错误：{message}", code=access_error_code(message))
    if isinstance(err, dict) and err:
        message = "；".join(str(v) for v in err.values() if v not in (None, "")) or str(err)
        raise NgaError(f"NGA 返回错误：{message}", code=access_error_code(message))

    data = payload.get("data")
    if isinstance(data, dict):
        msg = data.get("__MESSAGE")
        text = ""
        if isinstance(msg, str):
            text = msg
        elif isinstance(msg, list):
            text = " ".join(
                str(m.get("content") or m.get("msg") or "") if isinstance(m, dict) else str(m) for m in msg
            )
        text = text.strip()
        code = access_error_code(text)
        if code or any(word in text for word in ("无权", "不存在", "验证", "锁定", "错误")):
            raise NgaError(text, code=code)


def _iter_entries(container: Any) -> Iterable[tuple[Any, dict]]:
    if isinstance(container, dict):
        for key, value in container.items():
            if isinstance(value, dict):
                yield key, value
    elif isinstance(container, list):
        for value in container:
            if isinstance(value, dict):
                yield None, value


def extract_thread_infos(payload: Any) -> list[dict]:
    """从列表接口 JSON 中提取帖子摘要字典列表。"""
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, dict):
        data = payload

    containers: list[Any] = []
    for key in ("__T", "threads", "topics", "__THREADS"):
        candidate = data.get(key)
        if isinstance(candidate, (dict, list)):
            containers.append(candidate)
    # data 本身可能就是 tid -> 帖子信息
    if any(isinstance(v, dict) and ("tid" in v or "subject" in v) for v in data.values()):
        containers.append(data)

    results: list[dict] = []
    seen: set[int] = set()
    for container in containers:
        for key, entry in _iter_entries(container):
            tid = _as_int(entry.get("tid", key if key is not None else 0), 0)
            if not tid:
                tid = _as_int(key, 0)
            if not tid or tid in seen:
                continue
            subject = entry.get("subject") or entry.get("topic") or entry.get("title") or ""
            if isinstance(subject, dict):
                subject = subject.get("content") or subject.get("text") or ""
            subject = html.unescape(str(subject)).strip()
            if not subject:
                continue
            seen.add(tid)
            postdate = entry.get("postdate") or entry.get("lastpost") or entry.get("lastpostdate") or entry.get("ptime") or 0
            replies = entry.get("replies")
            if replies is None:
                replies = entry.get("reply", 0)
            results.append(
                {
                    "tid": tid,
                    "fid": entry.get("fid"),
                    "subject": subject,
                    "author": coerce_author(entry),
                    "authorid": coerce_authorid(entry),
                    "postdate": _as_int(postdate, 0),
                    "replies": _as_int(replies, 0),
                }
            )
    return results


def parse_thread_list_html(html_text: str) -> list[dict]:
    """从版块页面的帖子链接读取主题 ID 和标题。"""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_text or "", "html.parser")
    results: list[dict] = []
    seen: set[int] = set()
    for anchor in soup.select("a.topic[href]") or soup.select('a[href*="read.php?"]'):
        try:
            link = urlsplit(anchor["href"])
        except ValueError:
            continue
        if link.path.rsplit("/", 1)[-1] != "read.php":
            continue
        tid = _as_int(parse_qs(link.query).get("tid", [""])[0])
        if tid <= 0:
            continue
        subject = anchor.get_text(" ", strip=True)
        if not subject or tid in seen:
            continue
        if subject in ("回复", "查看", "详情", "下一页", "上一页"):
            continue
        seen.add(tid)
        row = anchor.find_parent("tr")
        replies = row.select_one(".replies") if row else None
        results.append(
            {
                "tid": tid,
                "subject": subject,
                "author": "",
                "authorid": "",
                "postdate": 0,
                "replies": _as_int(replies.get_text(strip=True).replace(",", "")) if replies else 0,
            }
        )
    return results


def extract_posts(payload: Any, tid: int) -> tuple[dict, list[dict]]:
    """从帖子详情接口 JSON 中提取 (主题信息, 楼层列表)。"""
    if not isinstance(payload, dict):
        return {}, []
    data = payload.get("data")
    if not isinstance(data, dict):
        data = payload

    thread_meta: dict = {}
    container = data.get("__T")
    if isinstance(container, dict):
        candidate = container if "subject" in container or "tid" in container else container.get(str(tid)) or container.get(tid)
        if not isinstance(candidate, dict):
            for value in container.values():
                if isinstance(value, dict) and ("subject" in value or "tid" in value):
                    candidate = value
                    break
        if isinstance(candidate, dict):
            thread_meta = candidate
    elif isinstance(container, list):
        for value in container:
            if isinstance(value, dict):
                thread_meta = value
                break
    if not thread_meta and ("subject" in data or "tid" in data):
        thread_meta = data
    thread_meta = dict(thread_meta)
    thread_meta["total_posts"] = _as_int(data.get("__ROWS"))

    posts_container = data.get("__R")
    if posts_container is None:
        posts_container = data.get("posts")

    users = data.get("__U")
    users = users if isinstance(users, dict) else {}
    posts: list[dict] = []
    seen_pid: set[int] = set()
    for key, entry in _iter_entries(posts_container):
        attachments = entry.get("attachs") or entry.get("attachments") or ""
        image_paths = _IMAGE_PATH.findall(html.unescape(str(attachments)))
        if "content" not in entry and "postcontent" not in entry and not image_paths:
            continue
        pid = _as_int(entry.get("pid", key), 0)
        if pid and pid in seen_pid:
            continue
        if pid:
            seen_pid.add(pid)
        content = entry.get("content")
        if content is None:
            content = entry.get("postcontent") or ""
        if isinstance(content, dict):
            content = content.get("content") or content.get("text") or ""
        lou = entry.get("lou")
        authorid = coerce_authorid(entry)
        user = users.get(authorid)
        username = user.get("username") if isinstance(user, dict) else ""
        posts.append(
            {
                "pid": pid,
                "lou": _as_int(lou, -1) if lou is not None else -1,
                "author": coerce_author(entry) or str(username or ""),
                "authorid": authorid,
                "postdate": _as_int(entry.get("postdate") or entry.get("ptime") or 0, 0),
                "content": str(content),
                "attachment_images": image_paths,
            }
        )

    posts.sort(key=lambda p: (p["lou"] < 0, p["lou"] if p["lou"] >= 0 else 0, p["pid"]))
    return thread_meta, posts


def parse_thread_html(html_text: str, tid: int) -> tuple[dict, list[dict]]:
    """帖子详情页 HTML 兜底解析（字段可能不完整，仅作最后手段）。"""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_text or "", "html.parser")
    subject = ""
    for selector in ("#topicTitleBox", "#topicTitle", "h1", "title"):
        node = soup.select_one(selector)
        if node and node.get_text(strip=True):
            subject = node.get_text(" ", strip=True)
            break

    posts: list[dict] = []
    nodes = soup.find_all(id=re.compile(r"^postcontent\d+$")) or soup.select(".postcontent, .post_content")
    for node in nodes:
        index = node.get("id", "").removeprefix("postcontent")
        row = node.find_parent(class_="postrow")
        author_node = soup.find(id="postauthor" + index)
        if not author_node and row:
            author_node = row.select_one(".author")
        anchor = row.select_one('a[name^="l"][href*="#pid"]') if row else None
        pid_match = re.search(r"#pid(\d+)", anchor["href"]) if anchor else None
        stamp = soup.find(id="postdate" + index)
        try:
            timestamp = int(datetime.fromisoformat(stamp.get_text(strip=True)).timestamp()) if stamp else 0
        except ValueError:
            timestamp = 0
        for child in node.select("script, style, img[src='about:blank']"):
            child.decompose()
        posts.append({
            "pid": int(pid_match[1]) if pid_match else 0,
            "lou": _as_int(anchor["name"][1:] if anchor else node.get("data-lou"), -1),
            "author": author_node.get_text(strip=True) if author_node else "",
            "authorid": "",
            "postdate": timestamp,
            "content": node.decode_contents(),
        })
    last_page = 0
    for link in soup.select('a[href*="read.php"][href*="page="]'):
        query = parse_qs(urlsplit(link.get("href", "")).query)
        if query.get("tid") == [str(tid)]:
            last_page = max(last_page, _as_int(query.get("page", [0])[0]))
    return {"subject": subject, "tid": tid, "last_page": last_page}, posts
