"""Small, bounded public A-share announcement adapter. No exchange credentials."""

from datetime import date
import json
import re
from urllib.parse import urlencode

from backend.observations.documents import pdf_text
from backend.observations.official import Article
from backend.observations.web import SourceError

ANNOUNCEMENTS = "https://np-anotice-stock.eastmoney.com/api/security/ann"
MAX_LIST_PAGES = 3
PAGE_SIZE = 30
SYMBOL = re.compile(r"(?:6[0-9]{5}\.SH|[03][0-9]{5}\.SZ|(?:[48][0-9]{5}|920[0-9]{3})\.BJ)")


def listing(page, symbol, start, end):
    try:
        payload = json.loads(page.content)
        rows = payload["data"]["list"]
        if not isinstance(rows, list):
            raise ValueError()
    except (KeyError, TypeError, ValueError, UnicodeError) as exc:
        raise SourceError("公告平台未返回有效列表，请稍后重试") from exc
    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        codes = row.get("codes") or []
        if not isinstance(codes, list) or not any(
            isinstance(item, dict) and item.get("stock_code") == symbol[:6] for item in codes
        ):
            continue
        code = str(row.get("art_code", ""))
        if not re.fullmatch(r"AN[0-9]{12,24}", code):
            continue
        try:
            published = date.fromisoformat(str(row.get("notice_date", ""))[:10]).isoformat()
        except ValueError:
            continue
        if not start <= published <= end:
            continue
        title = str(row.get("title_ch") or row.get("title") or "").strip()
        if title:
            result.append((code, published, title[:360]))
    return result, len(rows)


def scan_filings(symbol, query, retrieve, pdf, token):
    if not SYMBOL.fullmatch(symbol):
        raise SourceError("股票代码与交易所不匹配")
    limit = query.get("filing_limit", 5)
    words = [
        w.strip().casefold() for w in re.split(r"[,，、;；]", query.get("filing_keywords", "")) if w.strip()
    ]
    start, end = query["start"], query["end"]
    matches = {}
    checked = 0
    for page_no in range(1, MAX_LIST_PAGES + 1):
        token.check()
        params = {
            "sr": -1,
            "page_size": PAGE_SIZE,
            "page_index": page_no,
            "ann_type": "A",
            "stock_list": symbol[:6],
            "begin_time": start,
            "end_time": end,
        }
        page = retrieve(ANNOUNCEMENTS + "?" + urlencode(params))
        rows, count = listing(page, symbol, start, end)
        checked += count
        for code, published, title in rows:
            if not words or any(w in title.casefold() for w in words):
                matches.setdefault(code, (published, title))
        if count < PAGE_SIZE or len(matches) >= limit or not rows:
            break
    results = []
    errors = []
    ordered = sorted(matches.items(), key=lambda pair: pair[1][0], reverse=True)
    for code, (published, title) in ordered[:limit]:
        token.check()
        pdf_url = f"https://pdf.dfcfw.com/pdf/H2_{code}_1.pdf"
        try:
            content = pdf_text(pdf(pdf_url).content)
            token.check()
        except SourceError as exc:
            errors.append(str(exc))
            continue
        results.append(Article(title, pdf_url, published, content))
    note = f"东方财富 · 检查 {checked} 项，标题匹配 {len(matches)} 项，提取 {len(results)} 份 PDF"
    if errors:
        note += f"，{len(errors)} 份未读取（{errors[0]}）"
    if checked >= PAGE_SIZE * MAX_LIST_PAGES or len(matches) > limit:
        note += " · 已达本次查询上限"
    if errors and not results:
        raise SourceError(note)
    return results, note, bool(errors)
