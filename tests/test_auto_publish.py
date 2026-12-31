import argparse, contextlib, datetime as dt, email.utils, io, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import update_content as uc
import content_guard as guard
import verify_deploy

SITE = "https://deus-ex-machina-ism.com"
BODY = "Generative AI can understand meaning but explaining is not understanding causes. That is the issue."


def rss(lang, slugs, day=20):
    base = SITE + ("/en/" if lang == "en" else "/")
    items = "".join(
        "<item><title>%s %s</title><link>%s%s/</link><pubDate>%s</pubDate><description>d</description></item>"
        % ("Title" if lang == "en" else "題名", s, base, s,
           email.utils.format_datetime(dt.datetime(2026, 12, day, 20, tzinfo=dt.timezone.utc))) for s in slugs)
    return ("<rss><channel>%s</channel></rss>" % items).encode()


def atom(videos):
    entries = "".join(
        "<entry><yt:videoId>%s</yt:videoId><title>%s</title><published>2026-12-%02dT20:00:00+00:00</published></entry>"
        % (v, "English " + v if lang == "en" else "日本語 " + v, day) for v, lang, day in videos)
    return ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">%s</feed>'
            % entries).encode()


EN, JA = "AAAAAAAAAAA", "BBBBBBBBBBB"
BOTH = [(EN, "en", 20), (JA, "ja", 20)]
DOWN = RuntimeError("down")


class Fetch(unittest.TestCase):
    """cmd_fetch against fake feeds, on a temporary data directory."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        for name in uc.AUTO:
            (d / name).write_text('{"items": []}', encoding="utf-8")
        self.saved = (uc.DATA, uc.http_get, uc.fetch_og_image)
        self.addCleanup(lambda: (setattr(uc, "DATA", self.saved[0]), setattr(uc, "http_get", self.saved[1]),
                                 setattr(uc, "fetch_og_image", self.saved[2])))
        uc.DATA, uc.fetch_og_image = d, lambda url: None
        self.report = d / "report.txt"

    def run_fetch(self, en=("a",), ja=("a",), videos=BOTH):
        feeds = {uc.BLOG_FEEDS["en"]: en, uc.BLOG_FEEDS["ja"]: ja, uc.YT_FEED: videos}

        def get(url, **kw):
            v = feeds[url]
            if isinstance(v, Exception):
                raise v
            if isinstance(v, bytes):
                return v
            return atom(v) if url == uc.YT_FEED else rss("en" if "/en/" in url else "ja", v)
        uc.http_get = get
        before = self.items()
        uc.cmd_fetch(argparse.Namespace(dry_run=False, report=str(self.report)))
        after = self.items()
        self.assertEqual(guard.check_items(before, after), [])
        return after, self.report.read_text(encoding="utf-8")

    def items(self):
        return [i for n in uc.AUTO for i in json.loads((uc.DATA / n).read_text(encoding="utf-8"))["items"]]

    def assert_full_pairs(self, items):
        self.assertEqual(len(items), 2)
        for i in items:
            self.assertTrue(i["url_en"] and i["url_ja"] and i["title_ja"], i)
            self.assertTrue(i["title"].startswith(("Title", "English")), i["title"])

    def test_normal_and_idempotent(self):
        first, problems = self.run_fetch()
        self.assert_full_pairs(first)
        self.assertEqual(problems, "")
        self.assertEqual(self.run_fetch()[0], first)

    def test_stored_pairs_survive_japanese_only_feeds(self):
        first = self.run_fetch()[0]
        items = self.run_fetch(en=DOWN, videos=[(JA, "ja", 20)])[0]
        self.assert_full_pairs(items)
        self.assertEqual({i["id"] for i in items}, {i["id"] for i in first})
        video = [i for i in items if i["type"] == "video"][0]
        self.assertEqual(video["video_ids"], {"en": EN, "ja": JA})

    def test_stored_pairs_survive_english_only_feeds(self):
        self.run_fetch()
        items = self.run_fetch(ja=DOWN, videos=[(EN, "en", 20)])[0]
        self.assert_full_pairs(items)
        self.assertEqual([i for i in items if i["type"] == "video"][0]["video_ids"], {"en": EN, "ja": JA})

    def test_one_language_first_then_completed(self):
        items, problems = self.run_fetch(en=DOWN, videos=[(JA, "ja", 20)])
        self.assertEqual(len(items), 2)
        self.assertIn("blog feed en unavailable", problems)
        self.assert_full_pairs(self.run_fetch()[0])

    def test_blog_server_down_keeps_data_and_still_takes_videos(self):
        first = self.run_fetch()[0]
        items, problems = self.run_fetch(en=DOWN, ja=DOWN, videos=BOTH + [("CCCCCCCCCCC", "en", 21)])
        self.assertIn("blog feed en", problems)
        self.assertIn("blog feed ja", problems)
        self.assertEqual(len(items), len(first) + 1)

    def test_youtube_down_or_empty_keeps_data_and_still_takes_blog(self):
        first = self.run_fetch()[0]
        for broken in (DOWN, atom([]), b"<html>maintenance"):
            items, problems = self.run_fetch(en=("a", "b"), ja=("a", "b"), videos=broken)
            self.assertIn("YouTube feed unavailable", problems)
            self.assertEqual([i for i in items if i["type"] == "video"], [i for i in first if i["type"] == "video"])
            self.assertEqual(len([i for i in items if i["type"] == "essay"]), 2)

    def test_empty_or_broken_blog_response_is_reported(self):
        first = self.run_fetch()[0]
        items, problems = self.run_fetch(en=rss("en", []), ja=b"<html>maintenance")
        self.assertEqual(problems.count("unavailable"), 2)
        self.assertEqual(items, first)

    def test_feed_window_overrun_is_reported_and_history_kept(self):
        self.run_fetch()
        items, problems = self.run_fetch(en=("z",), ja=("z",), videos=[("ZZZZZZZZZZZ", "en", 28)])
        self.assertEqual(problems.count("possible missed items"), 3)
        self.assertEqual(len(items), 4)

    def test_late_second_video_joins_without_duplicate(self):
        self.run_fetch(videos=[(EN, "en", 20)])
        items = self.run_fetch()[0]
        self.assert_full_pairs(items)


class Guard(unittest.TestCase):
    def setUp(self):
        self.old = [{"id": "video:x", "type": "video", "title": "English", "title_ja": "日本語",
                     "url_en": "https://www.youtube.com/watch?v=" + EN, "url_ja": "https://www.youtube.com/watch?v=" + JA,
                     "video_ids": {"en": EN, "ja": JA}, "published_at": "2026-12-20", "image": None}]

    def errors(self, **change):
        return " ".join(guard.check_items(self.old, [dict(self.old[0], **change)]))

    def test_removal(self):
        self.assertIn("removed", " ".join(guard.check_items(self.old, [])))

    def test_degradation(self):
        self.assertIn("video_ids.ja", self.errors(video_ids={"en": EN, "ja": None}))
        self.assertIn("url_ja", self.errors(url_ja=None))
        self.assertIn("title_ja", self.errors(title_ja=None))
        self.assertIn("Japanese one", self.errors(title="日本語"))

    def test_duplicates(self):
        self.assertIn("duplicate", " ".join(guard.check_items(self.old, self.old + [dict(self.old[0], id="video:y")])))

    def test_unexpected_hosts_and_schemes(self):
        for bad in ("https://evil.example/x", "http://www.youtube.com/watch?v=" + EN, "javascript:alert(1)"):
            new = self.old + [dict(self.old[0], id="video:n", url_en=bad, url_ja=None)]
            self.assertIn("unexpected url_en", " ".join(guard.check_items(self.old, new)), bad)
        self.assertIn("unexpected image", self.errors(image="https://evil.example/a.png"))

    def test_page_outside_markers(self):
        page = "a " + uc.START + "old" + uc.END + " b"
        self.assertEqual(guard.check_page("index.html", page, page.replace("old", "new")), [])
        self.assertTrue(guard.check_page("index.html", page, page.replace(" b", " <script>")))

    def test_feed_markup_is_escaped(self):
        xml = rss("en", ["a"]).replace(b"Title a", b"&lt;![CDATA[x]]&gt; &amp;lt;script&amp;gt;alert(1)&amp;lt;/script&amp;gt; &amp;lt;!-- WHATS-NEW:END --&amp;gt;")
        items = uc.build_blog_items(uc.parse_blog_feed(xml, "en"))
        html = uc.render_section(items, "2026-12-21") + uc.render_archive(items)
        self.assertNotIn("<script>", html)
        self.assertNotIn(uc.END, html)


class Dates(unittest.TestCase):
    def test_day_month_year_boundaries(self):
        items = uc.build_blog_items(uc.parse_blog_feed(rss("en", ["a"], day=31), "en"))
        self.assertEqual(items[0]["published_at"], "2027-01-01")   # 20:00 UTC is the next day in Japan
        for today in ("2026-12-31", "2027-01-01", "2027-01-31", "2027-02-01", "2028-02-29", "2028-03-01"):
            self.assertIn("wn-week", uc.render_section(items, today, today))
        self.assertIn("January 2027", uc.render_archive(items))


class Publish(unittest.TestCase):
    """publish_content.sh against a local bare repository standing in for GitHub."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        seed = self.d / "seed"
        for p in ["data/" + n for n in uc.AUTO] + ["data/whats-new-state.json", "index.html", "updates/index.html",
                  "scripts/publish_content.sh", "scripts/content_guard.py", "scripts/update_content.py"]:
            (seed / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / p, seed / p)
        (seed / ".gitignore").write_text("__pycache__/\n")
        self.git(seed, "init", "-q", "-b", "main")
        self.commit(seed, "seed")
        self.git(self.d, "clone", "-q", "--bare", str(seed), "origin.git")
        self.git(self.d, "clone", "-q", "--depth", "1", (self.d / "origin.git").as_uri(), "run")   # like actions/checkout
        self.git(self.d, "clone", "-q", "origin.git", "other")

    def git(self, cwd, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com"] + list(args),
                              cwd=cwd, check=True, capture_output=True, text=True).stdout

    def commit(self, cwd, msg):
        self.git(cwd, "add", "-A")
        self.git(cwd, "commit", "-q", "-m", msg)

    def publish(self, pipeline_body, dry=False):
        script = self.d / "pipeline.sh"
        script.write_text("set -e\n" + pipeline_body + "\n")
        env = dict(os.environ, REPORT=str(self.d / "report"), PIPELINE="bash %s" % script,
                   DRY_RUN="true" if dry else "false", PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(["bash", "scripts/publish_content.sh"], cwd=self.d / "run", env=env,
                              capture_output=True, text=True)

    def log(self):
        return self.git(self.d / "origin.git", "log", "--format=%s", "main").split("\n")[:-1]

    CHANGE = "echo ' ' >> data/latest-blog.json"

    def test_publishes_allowed_change(self):
        r = self.publish(self.CHANGE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.log()), 2)

    def test_nothing_to_do(self):
        r = self.publish("true")
        self.assertEqual((r.returncode, len(self.log())), (0, 1), r.stdout + r.stderr)

    def test_dry_run_pushes_nothing(self):
        self.assertEqual(self.publish(self.CHANGE, dry=True).returncode, 0)
        self.assertEqual(len(self.log()), 1)

    def test_other_files_block_the_push(self):
        for extra in ("echo x > new.txt", "echo x >> scripts/update_content.py"):
            r = self.publish(self.CHANGE + "\n" + extra)
            self.assertNotEqual(r.returncode, 0, extra)
            self.assertIn("Unexpected changes", r.stdout)
            self.git(self.d / "run", "checkout", "-q", ".")
            self.git(self.d / "run", "clean", "-qfd")
        self.assertEqual(len(self.log()), 1)

    def test_deletion_blocks_the_push(self):
        r = self.publish("echo '{\"items\": []}' > data/latest-blog.json")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("would be removed", r.stdout)
        self.assertEqual(len(self.log()), 1)

    def test_concurrent_push_is_rebuilt_not_overwritten(self):
        other = self.d / "other"
        race = ('if [ ! -e {f} ]; then touch {f}; cd {o}; echo hi > manual.txt; git add manual.txt; '
                'git -c user.name=t -c user.email=t@example.com commit -qm manual; git push -q origin main; cd -; fi\n'
                ).format(f=self.d / "raced", o=other)
        r = self.publish(race + self.CHANGE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Push rejected", r.stdout)
        self.assertEqual(self.log()[:2], ["chore: refresh blog and YouTube content", "manual"])


class Deploy(unittest.TestCase):
    def setUp(self):    # the checker prints "::error::" lines, which Actions would show as real errors
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    WANT = {p: ("<a>%s%s%s</a>" % (guard.PAGES[p][0], p, guard.PAGES[p][1]) if p in guard.PAGES else p).encode()
            for p in verify_deploy.FILES}

    def check(self, ready_after):
        calls = []

        def get(url):
            route = url.split("example/")[1].split("?")[0]
            path = next(p for p, r in verify_deploy.FILES.items() if r == route)
            return self.WANT[path] if len(calls) >= ready_after else b"old"
        return verify_deploy.verify("https://site.example", expected=lambda: self.WANT, get=get, attempts=3,
                                    sleep=calls.append), len(calls)

    def test_immediate_delayed_and_failed(self):
        self.assertEqual(self.check(0), (0, 0))
        self.assertEqual(self.check(2), (0, 2))
        self.assertEqual(self.check(9), (1, 2))

    def test_injected_markup_is_ignored_but_stale_block_is_not(self):
        def run(change):
            def get(url):
                route = url.split("example/")[1].split("?")[0]
                return change(self.WANT[next(p for p, r in verify_deploy.FILES.items() if r == route)])
            return verify_deploy.verify("https://site.example", expected=lambda: self.WANT, get=get,
                                        attempts=1, sleep=lambda s: None)
        inject = lambda b: b.replace(b"</a>", b"<script src=beacon></script></a>")
        self.assertEqual(run(inject), 0)
        self.assertEqual(run(lambda b: b.replace(b"index.html", b"older")), 1)

    def test_unreachable_site_fails(self):
        def get(url):
            raise OSError("502")
        self.assertEqual(verify_deploy.verify("https://site.example", expected=lambda: self.WANT, get=get,
                                              attempts=2, sleep=lambda s: None), 1)


if __name__ == "__main__":
    unittest.main()
