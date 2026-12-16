from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
import unittest
from unittest.mock import patch

import pymupdf

from backend.cleaning.archive import PrunedArchive
from backend.core.jobs import JobBusy, JobSlot
from backend.crawler.timeline import CrawlTimeline
from backend.observations.official import scan_official, signal_tags
from backend.observations.web import Page
from backend.output.observations import latest_observation, persist_observation
from backend.platforms.social import entry_data, links, load_social, profile_data


def html(url, text):
    return Page(url, text.encode(), "text/html; charset=utf-8")


class CollectionTests(unittest.TestCase):
    def test_trend_preserves_the_origin_and_latest_counts_when_compacted(self):
        timeline = CrawlTimeline(1000)
        for minute in range(1, 600):
            timeline.record(1000 + minute * 60, minute, 2 * minute)
        snapshot = timeline.snapshot()
        self.assertLessEqual(len(snapshot["points"]), timeline.MAX_SAMPLES)
        self.assertGreater(snapshot["bucket_seconds"], 1)
        self.assertEqual(snapshot["points"][0], [1000, 0, 0])
        self.assertEqual(snapshot["points"][-1], [36940, 599, 1198])

    def test_stop_does_not_start_another_job_until_current_worker_exits(self):
        job = JobSlot()
        collecting, release = Event(), Event()

        def run(token):
            collecting.set()
            release.wait(2)
            token.check()
            self.fail("a cancelled job should stop at the next checkpoint")

        first = job.start(run)
        self.assertTrue(collecting.wait(1))
        self.assertEqual(job.stop()["state"], "stopping")
        with self.assertRaises(JobBusy):
            job.start(run)
        release.set()
        deadline = monotonic() + 2
        while job.status()["state"] == "stopping" and monotonic() < deadline:
            sleep(.01)
        self.assertEqual(job.status()["state"], "stopped")
        self.assertNotEqual(job.start(lambda token: 1)["id"], first["id"])

    def test_empty_html_uses_dynamic_page_and_extracts_attached_pdf(self):
        origin = "https://example.com/notices"
        release = "https://example.com/notices/2026-12-12/project"
        attachment = "https://example.com/files/agreement.pdf"
        pages = {
            origin: html(origin, "<main></main>"),
            release: html(release, '<article><h1>本公司发布项目进展公示</h1><p>见附件</p>'
                                    '<a href="/files/agreement.pdf">项目协议</a></article>'),
        }
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((70, 70), "本协议明确本次投资与中标安排", fontname="china-s")
            pages[attachment] = Page(attachment, pdf.tobytes(), "application/pdf")
        rendered = html(origin, f'<ul><li><a href="{release}">本公司发布项目进展公示</a>'
                                '<time datetime="2026-12-12"></time></li></ul>')
        rows, note = scan_official(pages.__getitem__, origin, "2026-12-10", "2026-12-12", render=lambda url: rendered)
        self.assertEqual(len(rows), 1)
        self.assertIn("本协议明确本次投资", rows[0].content)
        self.assertIn(attachment, rows[0].content)
        self.assertEqual(signal_tags(rows[0]), ["投资与融资", "采购与项目"])
        self.assertIn("浏览器渲染", note)
        self.assertIn("PDF 提取 1 份", note)

    def test_markdown_is_the_body_and_pruning_uses_the_selected_format(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            root = folder / "funds"
            body = "正文第一行\n\n正文第二行"
            result = {"id": "123456789abc", "query": {"start": "2026-12-01", "end": "2026-12-12"},
                      "items": [{"title": "真实正文", "url": "https://example.com/post", "content": body,
                                 "source": "示例测试", "published": "2026-12-10", "tags": ["投资"]}],
                      "people": [], "sources": [], "pruned_count": 0}
            result = persist_observation(root, "funds", result)
            self.assertEqual(Path(result["path"]).suffix, ".md")
            self.assertNotIn("正文第一行", (root / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(latest_observation(root)["items"][0]["content"], body)
            archive = PrunedArchive(folder)
            fields = dict(reason="规则原因", stage="测试", captured={"content": body})
            archive.save("funds", "单位", "示例", "https://example.com/post", **fields)
            self.assertEqual(archive.list("funds")[0][0]["captured"]["content"], body)
            compact = PrunedArchive(folder, {"filters": {"pruned_title_link_only": True}})
            compact.save("funds", "单位", "示例", "https://example.com/post", **fields)
            content = next((folder / "pruned").glob("**/*.md")).read_text(encoding="utf-8")
            self.assertEqual(content, "# 示例\n\nhttps://example.com/post\n")
            self.assertNotIn("captured", compact.list("funds")[0][0])

    def test_platform_markup_reads_public_content_and_rejects_login_pages(self):
        profile = "https://www.xiaohongshu.com/user/profile/123456789abcdef"
        note = "https://www.xiaohongshu.com/explore/abcdef0123456789?xsec_token=visible"
        document = html(profile, f'<h1 class="user-name">公开账号</h1><p class="user-desc">公开简介</p>'
                                 f'<a href="{note}">公开笔记</a>')
        self.assertEqual(profile_data(document, "rednote")["name"], "公开账号")
        self.assertEqual(links(document, "rednote", "entry")[0].url, note)
        article = html(note, '<h1 id="detail-title">公开笔记</h1><div id="detail-desc">正文内容</div>'
                             '<div class="comment-item"><span class="content">公开回复</span></div>')
        self.assertEqual(entry_data(article, "rednote")["replies"], ["公开回复"])
        login = html("https://www.xiaohongshu.com/login", '<h1 class="user-name">登录平台</h1>')
        self.assertFalse(profile_data(login, "rednote"))
        self.assertFalse(entry_data(login, "rednote"))
        metadata_only = html(profile, '<meta property="og:title" content="公开账号">')
        with patch("backend.platforms.social.fetch", return_value=metadata_only), patch(
            "backend.platforms.social.render_page", return_value=document,
        ) as renderer:
            page = load_social(profile, "a[href]", lambda page: bool(links(page, "rednote", "entry")),
                               usable_partial=lambda page: bool(profile_data(page, "rednote")))
            self.assertEqual(links(page, "rednote", "entry")[0].url, note)
            renderer.assert_called_once()
        qzone = "https://user.qzone.qq.com/12345678/blog/98765"
        self.assertEqual(entry_data(html(qzone, '<h1 class="blog_tit">公开日志</h1>'
                                               '<div class="blog_content">日志正文</div>'), "qzone")["content"], "日志正文")


if __name__ == "__main__":
    unittest.main()
