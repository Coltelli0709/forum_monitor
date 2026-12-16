"""Bounded, unauthenticated retrieval for public website and feed sources."""
from dataclasses import dataclass, field
from ipaddress import ip_address
import re
import socket
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup
from requests.certs import where
from urllib3 import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import HTTPError
from urllib3.util import Timeout
from urllib3.util.url import Url


class SourceError(RuntimeError):
    pass


def public_url(value: str) -> str:
    try:
        url = urlsplit(value)
        hostname = url.hostname or ""
        port = url.port
    except ValueError as exc:
        raise SourceError("网址格式有误") from exc
    if (url.scheme not in {"http", "https"} or not hostname or "." not in hostname
            or url.username is not None or url.password is not None
            or port not in (None, 443 if url.scheme == "https" else 80)
            or any(character.isspace() for character in value)):
        raise SourceError("请输入公开的 HTTP 或 HTTPS 网址")
    return urldefrag(value)[0]


def site_host(url: str) -> str:
    return (urlsplit(url).hostname or "").rstrip(".").removeprefix("www.")


def same_site(url: str, origin: str) -> bool:
    host, base = site_host(url), site_host(origin)
    return bool(host and base and (host == base or host.endswith("." + base)))


@dataclass
class Page:
    url: str
    content: bytes
    content_type: str = ""
    related: dict[str, bytes] = field(default_factory=dict)

    def parse(self) -> BeautifulSoup:
        charset = re.search(r"charset=([\w-]+)", self.content_type, flags=re.I)
        return BeautifulSoup(self.content, "html.parser", from_encoding=charset[1] if charset else None)


def fetch(url: str, *, pdf: bool = False, image: bool = False) -> Page:
    limit = 20_000_000 if pdf else 8_000_000 if image else 2_000_000
    current = public_url(url)
    for _ in range(4):
        parsed = urlsplit(current)
        hostname = parsed.hostname.encode("idna").decode("ascii")
        secure = parsed.scheme == "https"
        port = 443 if secure else 80
        try:
            addresses = list(dict.fromkeys(
                entry[4][0] for entry in socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
            ))
            ips = [ip_address(address) for address in addresses]
            if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
                raise SourceError("此网址未指向公开网站")
            timeout = Timeout(connect=3.0, read=4.0, total=7.0)
            if secure:
                pool = HTTPSConnectionPool(addresses[0], port, timeout=timeout,
                                           ca_certs=where(), assert_hostname=hostname, server_hostname=hostname)
            else:
                pool = HTTPConnectionPool(addresses[0], port, timeout=timeout)
            try:
                target = Url(path=parsed.path or "/", query=parsed.query or None).request_uri
                response = pool.request("GET", target, headers={"Host": hostname, "User-Agent": "Monitor/1.0"},
                                        retries=False, redirect=False, preload_content=False)
                if response.status in {301, 302, 303, 307, 308} and response.headers.get("Location"):
                    redirected = public_url(urljoin(current, response.headers["Location"]))
                    if not same_site(redirected, url):
                        raise SourceError("来源重定向到其他网站，请填写目标网站的网址")
                    current = redirected
                    continue
                if response.status != 200:
                    raise SourceError(f"来源返回 HTTP {response.status}")
                content_type = response.headers.get("Content-Type", "")
                kind = content_type.partition(";")[0].strip().lower()
                binary = (pdf and kind in {"application/pdf", "application/octet-stream"}) or (image and kind.startswith("image/"))
                if kind and not binary and not any(part in kind for part in ("html", "xml", "text/plain")):
                    raise SourceError("来源返回了不支持的内容格式")
                content = response.read(limit + 1, decode_content=True)
                if len(content) > limit:
                    raise SourceError(f"来源超过 {limit // 1_000_000} MB")
                return Page(current, content, content_type)
            finally:
                pool.close()
        except (HTTPError, OSError, UnicodeError) as exc:
            raise SourceError(f"无法连接 {hostname}（{type(exc).__name__}）") from exc
    raise SourceError("来源重定向次数过多")
