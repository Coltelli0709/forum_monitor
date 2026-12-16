"""NGA 列表、分页楼层与图片下载。

桌面采集按轮使用同一浏览器读取网页。独立 HTTP 客户端也支持 JSON 和静态 HTML。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import requests

from backend.core.bbcode import extract_image_urls
from backend.core.io_utils import now_iso
from backend.core.models import ImageRef, Post, ThreadRecord, ThreadSummary
from backend.platforms.nga.parser import (
    ACCESS_NOTICES,
    NgaError,
    coerce_author,
    extract_posts,
    extract_thread_infos,
    html_access_notice,
    parse_thread_html,
    parse_thread_list_html,
    raise_if_nga_error,
)

ATTACHMENT_BASE = "https://img.nga.cn/attachments/"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": "https://bbs.nga.cn/",
}

_IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")


def normalize_image_url(url: str) -> str:
    """把 NGA 帖子里的相对附件路径（./mon_xxx.jpg）补全为可下载的绝对 URL。"""
    url = (url or "").strip().strip("\"'")
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith(("http://", "https://")):
        return url
    if url.startswith("./"):
        url = url[2:]
    url = url.lstrip("/")
    if url.startswith("attachments/"):
        url = url[len("attachments/"):]
    return ATTACHMENT_BASE + url


class NgaClient:
    def __init__(
        self,
        base_url: str = "https://bbs.nga.cn",
        cookies: dict | None = None,
        timeout: float = 15.0,
        request_delay: float = 1.0,
        guest: bool = False,
    ):
        self.base_url = (base_url or "https://bbs.nga.cn").rstrip("/")
        self.timeout = max(1.0, float(timeout or 15.0))
        self.request_delay = max(0.0, float(request_delay or 0.0))
        self.guest = guest
        self.browser = None
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self.session.headers["Referer"] = self.base_url + "/"
        self.host = urlsplit(self.base_url).hostname
        for key, value in (cookies or {}).items():
            if self.host and value not in (None, ""):
                self.session.cookies.set(str(key), str(value), domain=self.host, secure=self.base_url.startswith("https:"))
        self._last_request_at = 0.0

    # ---------- 基础请求 ----------
    def _throttle(self) -> None:
        if self.request_delay <= 0:
            return
        wait = self.request_delay - (time.time() - self._last_request_at)
        if wait > 0:
            time.sleep(wait)

    def _get(self, path: str, params: dict | None = None) -> requests.Response:
        self._throttle()
        query = params or {}
        structured = "__output" in query
        headers = (
            {"Accept": "application/json, text/javascript, */*; q=0.01", "X-Requested-With": "XMLHttpRequest"}
            if structured else {"Accept": "text/html,application/xhtml+xml"}
        )
        url = f"{self.base_url}/{path}"
        resp = self.session.get(url, params=params, timeout=self.timeout, headers=headers)
        self._last_request_at = time.time()
        notice = ""
        if not structured or resp.status_code in (401, 403):
            notice = html_access_notice(self._decode(resp))
        if resp.status_code in (401, 403):
            payload = self._try_json(resp)
            if not notice and isinstance(payload, dict):
                try:
                    raise_if_nga_error(payload)
                except NgaError as exc:
                    notice = next((text for text, code in ACCESS_NOTICES.items() if code == exc.code), "")
        if notice or resp.status_code in (401, 403):
            route = f"{path}?{urlencode(query)}" if query else path
            message = f"NGA {'接口' if structured else '网页'} {route} 返回 HTTP {resp.status_code}"
            if notice:
                message += f"，页面提示「{notice}」"
            raise NgaError(message, code=ACCESS_NOTICES.get(notice, "http_denied"))
        resp.raise_for_status()
        return resp

    @staticmethod
    def _try_json(resp: requests.Response):
        try:
            return json.loads(NgaClient._decode(resp).lstrip("\ufeff"), strict=False)
        except ValueError:
            return None

    @staticmethod
    def _decode(resp: requests.Response) -> str:
        declared = resp.encoding
        for encoding in dict.fromkeys([declared, "utf-8-sig", "gb18030"]):
            if encoding and encoding.lower() != "iso-8859-1":
                try:
                    return resp.content.decode(encoding)
                except (LookupError, UnicodeError):
                    continue
        return resp.text

    # ---------- 列表 ----------
    def list_threads(self, fid: int, pages: int = 1, limit: int = 30) -> list[ThreadSummary]:
        results: list[ThreadSummary] = []
        seen: set[int] = set()
        pages = max(1, int(pages or 1))
        limit = max(1, int(limit or 30))

        for page in range(1, pages + 1):
            infos = self._list_page(fid, page)
            for info in infos:
                tid = int(info.get("tid") or 0)
                if not tid or tid in seen:
                    continue
                seen.add(tid)
                results.append(
                    ThreadSummary(
                        platform="nga",
                        fid=str(info.get("fid") or fid),
                        tid=tid,
                        subject=str(info.get("subject") or "").strip(),
                        author=str(info.get("author") or ""),
                        postdate=int(info.get("postdate") or 0),
                        replies=int(info.get("replies") or 0),
                        url=f"{self.base_url}/read.php?tid={tid}",
                    )
                )
                if len(results) >= limit:
                    return results
        return results

    def _list_page(self, fid: int, page: int) -> list[dict]:
        params = {"fid": fid, "page": page}
        if self.browser:
            text = self.browser.read("/thread.php?" + urlencode(params), 'a.topic[href*="read.php"]')
            return parse_thread_list_html(text)
        payload = self._structured_response("thread.php", params)
        infos = extract_thread_infos(payload)
        if infos:
            return infos
        resp = self._get("thread.php", params)
        return parse_thread_list_html(self._decode(resp))

    def _structured_response(self, path: str, params: dict) -> dict:
        try:
            resp = self._get(path, {**params, "__output": 11})
            payload = self._try_json(resp)
            if isinstance(payload, dict):
                raise_if_nga_error(payload)
                return payload
        except NgaError as exc:
            if not self.guest or exc.code not in {"not_logged_in", "guest_direct_denied", "http_denied"}:
                raise
        return {}

    # ---------- 详情 ----------
    def _fetch_read_page(self, tid: int, page: int) -> tuple[dict, list[dict]]:
        params: dict = {"tid": tid}
        if page > 1:
            params["page"] = page
        if self.browser:
            text = self.browser.read("/read.php?" + urlencode(params), ".postcontent[id^=postcontent]")
            return parse_thread_html(text, tid)
        meta, posts = extract_posts(self._structured_response("read.php", params), tid)
        if posts:
            return meta, posts
        html_resp = self._get("read.php", params)
        meta, posts = parse_thread_html(self._decode(html_resp), tid)
        if not posts and page == 1:
            raise NgaError(f"NGA 帖子网页 tid={tid} 中未解析出正文或楼层")
        return meta, posts

    def fetch_thread(self, summary: ThreadSummary, max_posts: int = 200, max_pages: int = 50) -> ThreadRecord:
        tid = int(summary.tid)
        meta: dict = {}
        raw_posts: list[dict] = []
        seen_ids: set[tuple[str, int]] = set()
        seen_pages: set[tuple] = set()
        max_posts = max(1, int(max_posts or 200))
        max_pages = max(1, int(max_pages or 50))
        reply_count = summary.replies + 1 if summary.replies > 0 else 0

        for page in range(1, max_pages + 1):
            if self.browser:
                self.browser.progress(f"读取帖子 {tid} · 第 {page} 页")
            if len(raw_posts) >= max_posts:
                break
            try:
                page_meta, page_posts = self._fetch_read_page(tid, page)
            except requests.HTTPError as exc:
                if raw_posts and exc.response is not None and exc.response.status_code == 404:
                    break
                raise
            if page_meta and not meta:
                meta = page_meta
            total_posts = page_meta.get("total_posts") or reply_count
            fingerprint = tuple((post["pid"], post["content"], post["author"]) for post in page_posts)
            if not fingerprint or fingerprint in seen_pages:
                break
            seen_pages.add(fingerprint)
            added = 0
            for item in page_posts:
                pid = item["pid"]
                floor = item["lou"]
                key = ("pid", pid) if pid else ("lou", floor) if floor >= 0 else ("index", len(raw_posts))
                if key in seen_ids:
                    continue
                seen_ids.add(key)
                raw_posts.append(item)
                added += 1
                if len(raw_posts) >= max_posts:
                    break
            if added == 0 or (total_posts and len(raw_posts) >= total_posts):
                break
            if (self.browser or page_meta.get("last_page")) and page >= page_meta["last_page"]:
                break

        posts: list[Post] = []
        for index, item in enumerate(raw_posts):
            content = str(item.get("content") or "")
            images: list[ImageRef] = []
            for raw_url in [*extract_image_urls(content), *item.get("attachment_images", [])]:
                normalized = normalize_image_url(raw_url)
                if normalized and all(img.url != normalized for img in images):
                    images.append(ImageRef(url=normalized))
            posts.append(
                Post(
                    pid=int(item.get("pid") or 0),
                    lou=item["lou"] if item["lou"] >= 0 else index,
                    author=str(item.get("author") or ""),
                    authorid=str(item.get("authorid") or ""),
                    postdate=int(item.get("postdate") or 0),
                    content=content,
                    images=images,
                )
            )

        subject = summary.subject or str(meta.get("subject") or "").strip()
        author = coerce_author(meta) or summary.author
        postdate = int(meta.get("postdate") or meta.get("ptime") or summary.postdate or 0)

        if posts:
            author = author or posts[0].author
            postdate = postdate or posts[0].postdate
        return ThreadRecord(
            platform="nga",
            fid=str(meta.get("fid") or summary.fid or ""),
            tid=tid,
            subject=subject,
            author=author,
            postdate=postdate,
            url=f"{self.base_url}/read.php?tid={tid}",
            crawled_at=now_iso(),
            posts=posts,
        )

    # ---------- 图片 ----------
    def download_image(self, url: str, dest_path: Path, timeout: float = 20.0) -> bool:
        dest_path = Path(dest_path)
        try:
            parsed = urlsplit(url)
            if parsed.netloc != urlsplit(self.base_url).netloc and (
                parsed.scheme != "https" or parsed.netloc not in {"img.nga.cn", "img4.nga.cn", "img4.nga.178.com", "img.nga.178.com"}
            ):
                return False
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            headers = {"User-Agent": DEFAULT_HEADERS["User-Agent"], "Referer": "https://bbs.nga.cn/"}
            self._throttle()
            self._last_request_at = time.time()
            with requests.get(url, headers=headers, timeout=timeout, stream=True, allow_redirects=False) as resp:
                resp.raise_for_status()
                if resp.is_redirect:
                    return False
                content_type = (resp.headers.get("content-type") or "").lower()
                if content_type and "image" not in content_type and "octet-stream" not in content_type:
                    return False
                size = 0
                with open(dest_path, "wb") as fh:
                    for chunk in resp.iter_content(65536):
                        if not chunk:
                            continue
                        size += len(chunk)
                        if size > 20 * 1024 * 1024:  # 20MB 上限，防止误下大文件
                            fh.close()
                            dest_path.unlink(missing_ok=True)
                            return False
                        fh.write(chunk)
            if size < 64:
                dest_path.unlink(missing_ok=True)
                return False
            return True
        except Exception:
            try:
                if dest_path.exists():
                    dest_path.unlink()
            except OSError:
                pass
            return False

    @staticmethod
    def guess_image_suffix(url: str) -> str:
        suffix = Path((url or "").split("?")[0]).suffix.lower()
        return suffix if suffix in _IMAGE_SUFFIXES else ".jpg"
