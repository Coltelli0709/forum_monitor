import json
from unittest import TestCase
from unittest.mock import patch

from pydantic import ValidationError

from backend.api.observations import FundsRequest
from backend.core.jobs import Cancellation, JobStopped
from backend.observations.filings import scan_filings
from backend.observations.official import Article, signal_tags
from backend.observations.web import SourceError, Page


def entry(i=1, code="002594", title="采购计划", published="2026-01-05"):
    return {
        "art_code": f"AN{i:018d}",
        "title": title,
        "codes": [{"stock_code": code}],
        "notice_date": published + " 00:00:00",
    }


def listing(*rows):
    return Page("https://example.org", json.dumps({"data": {"list": list(rows)}}).encode())


class FilingsTests(TestCase):
    def setUp(self):
        self.query = dict(
            start="2026-01-01", end="2026-01-10", filings=["002594.SZ"], filing_keywords="采购，扩产"
        )
        self.token = Cancellation()

    def test_contract_and_legacy(self):
        self.assertEqual(FundsRequest(**self.query).organizations, [])
        self.assertEqual(
            FundsRequest(start="2026-01-01", end="2026-01-02", organizations=["icbc"]).filings, []
        )
        for invalid in (
            {"filings": []},
            {"filings": ["002594.SH"]},
            {"filings": ["../bad"]},
            {"filing_limit": 11},
        ):
            with self.assertRaises(ValidationError):
                FundsRequest(**{**self.query, **invalid})

    @patch("backend.observations.filings.pdf_text", return_value="公告正文")
    def test_before_pdf_filter(self, extract):
        data = listing(
            entry(),
            entry(),
            entry(2, code="601398"),
            entry(3, title="其他"),
            entry(4, published="2025-01-05"),
            dict(entry(), art_code="../invalid"),
        )
        found, note, partial = scan_filings(
            "002594.SZ", self.query, lambda url: data, lambda url: Page(url, b"pdf"), self.token
        )
        self.assertFalse(partial)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].content, "公告正文")
        self.assertIn("提取 1 份", note)
        self.assertEqual(extract.call_count, 1)
        self.assertNotIn("投资与融资", signal_tags(Article("投资者关系活动记录表", "")))

    @patch("backend.observations.filings.pdf_text", side_effect=[SourceError("扫描件"), "正常正文"])
    def test_partial_and_cancel(self, extract):
        data = listing(entry(), entry(2), entry(3))
        rows, note, partial = scan_filings(
            "002594.SZ",
            dict(self.query, filing_limit=2),
            lambda url: data,
            lambda url: Page(url, b""),
            self.token,
        )
        self.assertTrue(partial)
        self.assertEqual(len(rows), 1)
        self.assertIn("扫描件", note)
        self.token.event.set()
        with self.assertRaises(JobStopped):
            scan_filings("002594.SZ", self.query, None, None, self.token)

    def test_malformed_provider_response(self):
        with self.assertRaises(SourceError):
            scan_filings("002594.SZ", self.query, lambda url: Page(url, b"<html/>"), None, self.token)
