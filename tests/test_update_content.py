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
            self.assertEqual(uc.render_section([item()], "2026-02-01", for_hash=True), uc.render_section([item()], "2026-03-01", for_hash=True))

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

def wk(**kw):
    d = dict(id="e1", type="essay", title="Some Long Title — With A Subtitle Part", status="published",
             published_at="2026-12-20", url_en="https://deus-ex-machina-ism.com/en/e1/", featured=False, pinned=False, priority=0,
             featured_from=None, featured_until=None, research_topics=[], related_links=[])
    d.update(kw); return d

CFG = dict(uc.WEEKLY_DEFAULTS)
class Weekly(unittest.TestCase):
    def topics(self, items, today="2026-12-20"):
        return uc.week_topics(items, today, CFG)
    def test_window_boundaries(self):
        its = [wk(id="a", published_at="2026-12-13"), wk(id="b", published_at="2026-12-14"),
               wk(id="c", published_at="2026-12-20"), wk(id="d", published_at="2026-12-21")]
        self.assertEqual(sorted(t["ids"][0] for t in self.topics(its)), ["b", "c"])
    def test_period_label(self):
        s, e = uc.week_window("2026-12-20", 7)
        self.assertEqual(uc.fmt_period(s, e), "December 14\u201320, 2026")
        s, e = uc.week_window("2027-01-03", 7)
        self.assertEqual(uc.fmt_period(s, e), "December 28, 2026 \u2013 January 3, 2027")
    def test_jst_conversion(self):
        en = uc.parse_blog_feed(feed([("A", "https://deus-ex-machina-ism.com/en/x/", "Sat, 19 Dec 2026 20:16:48 +0000", P)]), "en")
        self.assertEqual(uc.build_blog_items(en)[0]["published_at"], "2026-12-20")
        x = ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"><entry><yt:videoId>AAAAAAAAAAA</yt:videoId>'
             '<title>t</title><published>2026-12-19T16:00:00+00:00</published></entry></feed>').encode()
        self.assertEqual(uc.parse_youtube(x)[0]["date"], "2026-12-20")
    def test_draft_archived_excluded(self):
        self.assertEqual(self.topics([wk(status="draft"), wk(id="z", status="archived")]), [])
    def test_topic_id_merges_en_ja_article_and_video(self):
        its = [wk(id="a", topic_id="t1", url_ja="https://deus-ex-machina-ism.com/x/"),
               wk(id="v", type="video", topic_id="t1", url_en="https://www.youtube.com/watch?v=AAAAAAAAAAA",
                  url_ja="https://www.youtube.com/watch?v=BBBBBBBBBBB")]
        t = self.topics(its)
        self.assertEqual(len(t), 1)
        labels = [l for l, _, _ in t[0]["links"]]
        self.assertEqual(labels, ["Read in English", "\u65e5\u672c\u8a9e\u3067\u8aad\u3080", "Watch in English", "\u65e5\u672c\u8a9e\u3067\u898b\u308b"])
    def test_yt_ref_formal_link_but_not_date_proximity(self):
        post = wk(id="a", yt_refs={"en": "The Video: Title!"})
        vid = wk(id="v", type="video", title="The Video Title", url_en="https://www.youtube.com/watch?v=AAAAAAAAAAA")
        other = wk(id="w", type="video", title="Unrelated", url_en="https://www.youtube.com/watch?v=CCCCCCCCCCC")
        self.assertEqual(sorted(len(t["ids"]) for t in self.topics([post, vid, other])), [1, 2])
    def test_no_dead_links(self):
        t = self.topics([wk(url_en=None, url_ja="https://deus-ex-machina-ism.com/x/")])[0]
        self.assertEqual([l for l, _, _ in t["links"]], ["\u65e5\u672c\u8a9e\u3067\u8aad\u3080"])
    def test_max_topics_and_extra_link(self):
        its = [wk(id="i%d" % n, published_at="2026-12-%02d" % (14 + n % 7)) for n in range(10)]
        h = uc.render_week(its, "2026-12-20")
        self.assertEqual(h.count("<h5"), 7); self.assertIn("3 more this week", h)
    def test_book_only_when_dated_in_window(self):
        pinned = wk(id="b", type="book", pinned=True, published_at=None, url_en=None)
        self.assertEqual(self.topics([pinned]), [])
        self.assertEqual(len(self.topics([wk(id="b2", type="book", published_at="2026-12-16")])), 1)
    def test_intro_books_excluded(self):
        self.assertEqual(self.topics([wk(type="book", group="introductory")]), [])
    def test_short_title(self):
        self.assertEqual(uc.auto_short_title("Join Integrity Receipts in Decision Trace Fabric — Proving the Integrity"),
                         "Join Integrity Receipts in Decision Trace Fabric")
    def test_manual_overview_priority_and_expiry(self):
        old = uc.load_manual_summary
        uc.load_manual_summary = lambda: {"overview_en": "MANUAL", "period_start": "2026-12-14", "period_end": "2026-12-20"}
        try:
            tp = self.topics([wk()])
            self.assertEqual(uc.week_overview(tp, "2026-12-20"), "MANUAL")
            self.assertNotEqual(uc.week_overview(tp, "2026-12-21"), "MANUAL")
        finally:
            uc.load_manual_summary = old
    def test_auto_overview_factual(self):
        old = uc.load_manual_summary
        uc.load_manual_summary = lambda: None
        try:
            o = uc.week_overview(self.topics([wk(research_topics=["knowledge-flow"])]), "2026-12-20")
        finally:
            uc.load_manual_summary = old
        self.assertIn("1 essay", o); self.assertIn("Knowledge Flow", o)
    def test_empty_week_fresh_vs_stale(self):
        self.assertIn("No new essays", uc.render_week([], "2026-12-20", fresh=True))
        h = uc.render_week([], "2026-12-20", fresh=False)
        self.assertNotIn("No new essays", h); self.assertIn("/updates/", h)
    def test_escaping(self):
        h = uc.render_week([wk(display_title="<b>x</b>", short_description="<script>")], "2026-12-20")
        self.assertNotIn("<b>x</b>", h); self.assertNotIn("<script>", h)
    def test_cards_unaffected_by_weekly(self):
        its = [wk(id="a"), wk(id="b", published_at="2026-12-14")]
        a = [c["id"] for c in uc.select_home(its, "2026-12-20")]
        uc.render_week(its, "2026-12-20")
        self.assertEqual(a, [c["id"] for c in uc.select_home(its, "2026-12-20")])
    def test_history_kept_beyond_feed(self):
        old = [dict(wk(id="old%d" % n), published_at="2026-01-%02d" % (n % 28 + 1)) for n in range(60)]
        self.assertEqual(len(uc.merge(old, [], uc.blog_keys)), 60)
    def test_video_pair_via_blog_announcement(self):
        vids = [{"id": "AAAAAAAAAAA", "title": "Same Topic | EN", "date": "2026-12-19", "udate": "2026-12-19", "lang": "en", "ts": "2026-12-19T01:00:00Z"},
                {"id": "BBBBBBBBBBB", "title": "同じ話題｜JA", "date": "2026-12-19", "udate": "2026-12-19", "lang": "ja", "ts": "2026-12-19T01:00:00Z"},
                {"id": "CCCCCCCCCCC", "title": "Another EN", "date": "2026-12-19", "udate": "2026-12-19", "lang": "en", "ts": "2026-12-19T02:00:00Z"}]
        blog = [{"yt_refs": {"en": "Same Topic | EN", "ja": "同じ話題｜JA"}}]
        items = uc.build_video_items(vids, blog)
        self.assertEqual(sorted(bool(i["url_en"]) + bool(i["url_ja"]) for i in items), [1, 2])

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
