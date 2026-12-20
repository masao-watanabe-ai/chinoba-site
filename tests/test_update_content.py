import datetime as dt, json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import update_content as uc

def feed(items):
    body = "".join("<item><title>%s</title><link>%s</link><pubDate>%s</pubDate><category>Knowledge Flow</category>"
                   "<description>d</description><content:encoded><![CDATA[<p>%s</p>]]></content:encoded></item>" % i for i in items)
    return ('<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>%s</channel></rss>' % body).encode()

P = "Generative AI can understand meaning but explaining is not understanding causes. That is the issue."
class Blog(unittest.TestCase):
    def test_pairs_same_slug_close_time(self):
        en = uc.parse_blog_feed(feed([("A", "https://deus-ex-machina-ism.com/en/x/", "Sat, 19 Dec 2026 20:16:48 +0000", P)]), "en")
        ja = uc.parse_blog_feed(feed([("あ", "https://deus-ex-machina-ism.com/x/", "Sat, 19 Dec 2026 20:16:40 +0000", P)]), "ja")
        it = uc.build_blog_items(en + ja)
        self.assertEqual(len(it), 1)
        self.assertTrue(it[0]["url_en"] and it[0]["url_ja"])
        self.assertEqual(it[0]["research_topics"], ["knowledge-flow"])
    def test_no_guess_pairing_different_slug(self):
        en = uc.parse_blog_feed(feed([("A", "https://deus-ex-machina-ism.com/en/a/", "Sat, 19 Dec 2026 20:00:00 +0000", P)]), "en")
        ja = uc.parse_blog_feed(feed([("あ", "https://deus-ex-machina-ism.com/b/", "Sat, 19 Dec 2026 20:00:00 +0000", P)]), "ja")
        self.assertEqual(len(uc.build_blog_items(en + ja)), 2)
    def test_same_slug_far_apart_not_paired(self):
        en = uc.parse_blog_feed(feed([("A", "https://deus-ex-machina-ism.com/en/a/", "Sat, 19 Dec 2026 20:00:00 +0000", P)]), "en")
        ja = uc.parse_blog_feed(feed([("あ", "https://deus-ex-machina-ism.com/a/", "Mon, 21 Dec 2026 20:00:00 +0000", P)]), "ja")
        self.assertEqual(len(uc.build_blog_items(en + ja)), 2)
    def test_rejects_foreign_host(self):
        self.assertEqual(uc.parse_blog_feed(feed([("A", "https://evil.example/en/x/", "Sat, 19 Dec 2026 20:00:00 +0000", P)]), "en"), [])
    def test_summary_skips_video_and_books_lines(self):
        h = "<p>🎥 The YouTube version is also available:</p><p>Title | Demo</p><p>Books: X</p><p>%s</p>" % P
        self.assertEqual(uc.summarize(h, ""), P)

class Video(unittest.TestCase):
    V = [{"id": "AAAAAAAAAAA", "title": "English", "date": "2026-12-19", "lang": "en"},
         {"id": "BBBBBBBBBBB", "title": "日本語", "date": "2026-12-19", "lang": "ja"}]
    def test_pair_exactly_one_each(self):
        it = uc.build_video_items(self.V)
        self.assertEqual(len(it), 1); self.assertTrue(it[0]["url_en"] and it[0]["url_ja"])
    def test_ambiguous_day_not_paired(self):
        v = self.V + [{"id": "CCCCCCCCCCC", "title": "Another", "date": "2026-12-19", "lang": "en"}]
        self.assertEqual(len(uc.build_video_items(v)), 3)
    def test_parse_skips_bad_ids(self):
        x = ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">'
             '<entry><yt:videoId>bad id</yt:videoId><title>t</title><published>2026-12-19T00:00:00+00:00</published></entry></feed>').encode()
        self.assertEqual(uc.parse_youtube(x), [])
    def test_merge_idempotent_and_dedupes_late_pair(self):
        single = uc.build_video_items([self.V[0]])
        merged = uc.merge(single, uc.build_video_items(self.V), uc.video_keys)
        merged2 = uc.merge(merged, uc.build_video_items(self.V), uc.video_keys)
        self.assertEqual(len(merged2), 1); self.assertEqual(merged, merged2)
        self.assertTrue(merged2[0]["url_ja"])

def item(**kw):
    d = dict(id="x", type="essay", title="T", status="published", published_at="2026-01-01",
             url_en="https://deus-ex-machina-ism.com/en/x/", featured=False, pinned=False, priority=0,
             featured_from=None, featured_until=None)
    d.update(kw); return d

class Validate(unittest.TestCase):
    def test_ok(self): self.assertEqual(uc.validate_item(item(), "i"), [])
    def test_bad_url(self): self.assertTrue(uc.validate_item(item(url_en="javascript:alert(1)"), "i"))
    def test_bad_status_type_date(self):
        self.assertTrue(uc.validate_item(item(status="live"), "i"))
        self.assertTrue(uc.validate_item(item(type="x"), "i"))
        self.assertTrue(uc.validate_item(item(published_at="yesterday"), "i"))
    def test_published_needs_link(self): self.assertTrue(uc.validate_item(item(url_en=None), "i"))
    def test_draft_without_links_ok(self): self.assertEqual(uc.validate_item(item(url_en=None, status="draft", published_at=None), "i"), [])
    def test_data_files_valid(self): uc.load_all(strict=True)

class Select(unittest.TestCase):
    def test_priority_pinned_featured_latest(self):
        a, b = item(id="a", published_at="2026-01-02"), item(id="b", published_at="2026-01-01")
        self.assertEqual(uc.select_home([a, b], "2026-02-01")[0]["id"], "a")
        b["featured"] = True
        self.assertEqual(uc.select_home([a, b], "2026-02-01")[0]["id"], "b")
        a["pinned"] = True
        self.assertEqual(uc.select_home([a, b], "2026-02-01")[0]["id"], "a")
    def test_draft_archived_hidden(self):
        self.assertEqual(uc.select_home([item(status="draft"), item(id="y", status="archived")], "2026-02-01"), [])
    def test_window(self):
        a = item(featured=True, featured_from="2026-03-01", featured_until="2026-03-31")
        self.assertEqual(uc.select_home([a], "2026-02-01"), [])
        self.assertEqual(len(uc.select_home([a], "2026-03-15")), 1)
        self.assertEqual(uc.select_home([a], "2026-04-01"), [])
    def test_book_slot_only_when_pinned_or_featured(self):
        self.assertEqual(uc.select_home([item(type="book", url_en=None)], "2026-02-01"), [])
        self.assertEqual(len(uc.select_home([item(type="book", pinned=True)], "2026-02-01")), 1)
    def test_priority_breaks_ties(self):
        a, b = item(id="a", priority=1), item(id="b", priority=5, published_at="2020-01-01")
        self.assertEqual(uc.select_home([a, b], "2026-02-01")[0]["id"], "b")

class Render(unittest.TestCase):
    def test_escapes_and_hides_missing_lang(self):
        h = uc.render_card(item(title="<script>alert(1)</script>", url_ja=None))
        self.assertNotIn("<script>", h); self.assertNotIn("日本語", h)
    def test_both_langs(self):
        self.assertIn("日本語", uc.render_card(item(url_ja="https://deus-ex-machina-ism.com/x/")))

class Display(unittest.TestCase):
    def test_display_overrides_and_fallback(self):
        h = uc.render_card(item(title="Long official title", display_title="Short", short_description="Brief", description="Full"))
        self.assertIn("<h3>Short</h3>", h); self.assertIn("Brief", h); self.assertNotIn("Long official", h)
        h = uc.render_card(item(title="Long official title", description="Full"))
        self.assertIn("Long official title", h); self.assertIn("Full", h)
    def test_video_has_play_overlay_and_image_fallback(self):
        v = uc.render_card(item(type="video", image="https://img.youtube.com/vi/AAAAAAAAAAA/hqdefault.jpg"))
        self.assertIn("wn-play", v)
        self.assertIn("wn-fallback", uc.render_card(item(type="video", image=None)))
    def test_updated_date_only_on_change(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            a = uc.render_section([item()], "2026-02-01", "2026-02-01")
            self.assertIn("Updated", a)
            self.assertEqual(uc.render_section([item()], "2026-02-01"), uc.render_section([item()], "2026-03-01"))

class SharedImage(unittest.TestCase):
    def test_essay_uses_shared_image_not_og(self):
        h = uc.render_card(item(image="https://i0.wp.com/deus-ex-machina-ism.com/x.jpg", url_ja="https://deus-ex-machina-ism.com/x/"))
        self.assertIn("blog-homepage-en.webp", h); self.assertNotIn("i0.wp.com", h)
        self.assertIn('href="https://deus-ex-machina-ism.com/en/"', h)
        self.assertIn('alt="Deus Ex Machina — Research Blog"', h)
        self.assertIn('https://deus-ex-machina-ism.com/en/x/', h)   # title/lang links stay per-article
    def test_fallback_when_config_missing(self):
        old = uc.site_config; uc.site_config = lambda: None
        try:
            h = uc.render_card(item(image="https://i0.wp.com/deus-ex-machina-ism.com/x.jpg"))
        finally:
            uc.site_config = old
        self.assertIn("i0.wp.com", h)
    def test_other_types_unchanged(self):
        self.assertIn("img.youtube.com", uc.render_card(item(type="video", image="https://img.youtube.com/vi/AAAAAAAAAAA/hqdefault.jpg")))
    def test_refresh_keeps_config(self):
        before = (uc.DATA / "site-config.json").read_text()
        uc.merge([], [], uc.blog_keys)
        self.assertEqual(before, (uc.DATA / "site-config.json").read_text())

class Safety(unittest.TestCase):
    def test_empty_or_failed_feed_keeps_existing(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); (d / "latest-blog.json").write_text('{"items":[{"id":"keep"}]}'); (d / "latest-videos.json").write_text('{"items":[{"id":"keep"}]}')
            old_data, old_get = uc.DATA, uc.http_get
            uc.DATA = d
            uc.http_get = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down"))
            try:
                class A: dry_run = False
                self.assertEqual(uc.cmd_fetch(A), 0)
                uc.http_get = lambda *a, **k: b'<rss><channel></channel></rss>'
                uc.cmd_fetch(A)
            finally:
                uc.DATA, uc.http_get = old_data, old_get
            self.assertIn("keep", (d / "latest-blog.json").read_text())
            self.assertIn("keep", (d / "latest-videos.json").read_text())

if __name__ == "__main__":
    unittest.main()
