#!/usr/bin/env python3
"""Content pipeline for "What's New at Chinoba" (stdlib only, Python 3.9+).

Subcommands
  fetch     Pull blog (WordPress RSS, EN+JA) and YouTube (channel RSS) into
            data/latest-blog.json and data/latest-videos.json.
  validate  Validate every data/*.json file.
  render    Regenerate the What's New section in index.html and updates/index.html.
  all       fetch -> validate -> render.

Only latest-blog.json / latest-videos.json are ever written by `fetch`.
Manual files (featured-topics.json, publications.json) are never modified.
Use --dry-run to print a diff summary without writing anything.
"""
import argparse
import datetime as dt
import email.utils
import html
import http.client
import json
import logging
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    JST = ZoneInfo("Asia/Tokyo")
except Exception:                      # tzdata missing: Japan has no DST, fixed offset is exact
    JST = dt.timezone(dt.timedelta(hours=9), "JST")
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
log = logging.getLogger("update_content")

BLOG_FEEDS = {
    "en": "https://deus-ex-machina-ism.com/en/feed/",
    "ja": "https://deus-ex-machina-ism.com/feed/",
}
YT_CHANNEL_ID = "UCN9bCGioO2W6wzgVmmpmOzg"
YT_FEED = "https://www.youtube.com/feeds/videos.xml?channel_id=" + YT_CHANNEL_ID
BLOG_HOSTS = {"deus-ex-machina-ism.com"}
YT_HOSTS = {"www.youtube.com", "youtube.com", "youtu.be"}
MAX_STORED = 400   # keep history: the archive must not lose items that left the RSS window
USER_AGENT = "chinoba.org-content-updater/1.0"

# Research areas (slug -> label); used to map blog categories/tags to research pages.
AREAS = {
    "philosophy-of-ai": "Philosophy of AI",
    "decision-trace-model": "Decision Trace Model",
    "knowledge-flow": "Knowledge Flow",
    "trust-infrastructure": "Trust Infrastructure",
    "runtime-society": "Runtime Society",
    "ai-coordination": "AI Coordination",
    "multi-agent-systems": "Multi-Agent Systems",
    "governance-boundary-systems": "Governance & Boundary Systems",
    "foundational-ai-technologies": "Foundational AI Technologies",
    "graph-intelligence-relational-systems": "Graph Intelligence & Relational Systems",
    "emergent-distributed-intelligence": "Emergent & Distributed Intelligence",
    "physical-ai-cyber-physical-systems": "Physical AI & Cyber-Physical Systems",
    "public-ai-algorithmic-governance": "Public AI & Algorithmic Governance",
    "ai-economics-intelligence-field-economics": "AI Economics & Intelligence Field Economics",
    "ai-infrastructure-hardware": "AI Infrastructure & Hardware",
    "case-study": "Case Study",
}
_NORM = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
AREA_BY_NAME = {_NORM(v): k for k, v in AREAS.items()}

TYPES = {"essay", "video", "book", "research_update", "demo", "talk",
         "technical_note", "open_source"}
STATUSES = {"draft", "published", "archived"}
TYPE_LABEL = {"essay": "Featured Essay", "video": "Latest Video", "book": "New Publication",
              "research_update": "Research Update", "demo": "Interactive Demonstration",
              "talk": "Conference & Talk", "technical_note": "Technical Note",
              "open_source": "Open Source Release"}
ARCHIVE_LABEL = {"essay": "Essay", "video": "Video", "book": "Book",
                 "research_update": "Research", "demo": "Demo", "talk": "Talk",
                 "technical_note": "Technical note", "open_source": "Open source"}


# ----------------------------------------------------------------- validation
def _is_date(v):
    try:
        dt.date.fromisoformat(v[:10])
        return len(v) >= 10
    except (TypeError, ValueError):
        return False


def safe_url(u, hosts=None):
    """http(s) URL (optionally host-restricted) or a site-relative path."""
    if not isinstance(u, str) or not u or any(c in u for c in " \t\r\n<>\"'`\\"):
        return False
    if u.startswith("/") and not u.startswith("//"):
        return True
    p = urllib.parse.urlparse(u)
    if p.scheme not in ("http", "https") or not p.netloc:
        return False
    return hosts is None or p.hostname in hosts


def validate_item(it, where):
    errs = []
    def e(msg): errs.append("%s: %s" % (where, msg))
    if not isinstance(it, dict):
        return ["%s: item is not an object" % where]
    for k in ("id", "type", "title", "status"):
        if not isinstance(it.get(k), str) or not it.get(k):
            e("missing/invalid '%s'" % k)
    if it.get("type") not in TYPES: e("type must be one of %s" % sorted(TYPES))
    if it.get("status") not in STATUSES: e("status must be one of %s" % sorted(STATUSES))
    for k in ("published_at", "updated_at", "featured_from", "featured_until"):
        if it.get(k) is not None and not _is_date(it[k]): e("'%s' must be ISO date or null" % k)
    for k in ("featured", "pinned"):
        if k in it and not isinstance(it[k], bool): e("'%s' must be boolean" % k)
    if "priority" in it and (not isinstance(it["priority"], int) or isinstance(it["priority"], bool)):
        e("'priority' must be integer")
    for k in ("url_en", "url_ja", "image"):
        if it.get(k) is not None and not safe_url(it[k]): e("'%s' is not a safe URL: %r" % (k, it[k]))
    for k in ("title_ja", "description", "description_ja", "display_title", "display_title_ja",
              "short_description", "short_description_ja"):
        if it.get(k) is not None and not isinstance(it[k], str): e("'%s' must be string" % k)
    rt = it.get("research_topics", [])
    if not isinstance(rt, list) or any(not isinstance(x, str) for x in rt): e("'research_topics' must be list of strings")
    for rl in (it.get("related_links") or []) + (it.get("weekly_related_links") or []):
        if not (isinstance(rl, dict) and isinstance(rl.get("label"), str) and safe_url(rl.get("url"))):
            e("invalid related_links entry %r" % (rl,))
    if it.get("status") == "published":
        if not (it.get("url_en") or it.get("url_ja")) and it.get("type") != "book":
            e("published non-book items need url_en or url_ja")
        if it.get("type") in ("essay", "video") and not it.get("published_at"):
            e("published essay/video needs published_at")
    return errs


def validate_file(path, auto=False):
    errs = []
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        return ["%s: cannot read/parse: %s" % (path, ex)], []
    items = doc.get("items") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        return ["%s: top-level 'items' list required" % path], []
    ids = set()
    for i, it in enumerate(items):
        w = "%s[%d]" % (Path(path).name, i)
        errs += validate_item(it, w)
        if isinstance(it, dict):
            if it.get("id") in ids: errs.append("%s: duplicate id %r" % (w, it.get("id")))
            ids.add(it.get("id"))
    return errs, items


MANUAL = ["featured-topics.json", "publications.json"]
AUTO = ["latest-blog.json", "latest-videos.json"]


def load_all(strict=True):
    errs, items = [], []
    for name in MANUAL + AUTO:
        er, its = validate_file(DATA / name)
        errs += er
        items += its
    all_ids = [i.get("id") for i in items if isinstance(i, dict)]
    for d in {x for x in all_ids if all_ids.count(x) > 1}:
        errs.append("id %r is used in more than one data file" % d)
    if errs and strict:
        raise SystemExit("Validation failed:\n  " + "\n  ".join(errs))
    return items, errs


# ------------------------------------------------------------------ fetching
def http_get(url, timeout=20, retries=3):
    last = None
    for n in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(5_000_000)
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as ex:
            last = ex
            log.warning("GET %s failed (%s), attempt %d/%d", url, ex, n + 1, retries)
            time.sleep(min(2 ** n, 8))
    raise RuntimeError("giving up on %s: %s" % (url, last))


def strip_html(s):
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s or "")
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def summarize(content_html, fallback_html, limit=220):
    """First real paragraph; skips the '🎥 YouTube version…' boilerplate line."""
    for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", content_html or ""):
        t = strip_html(p)
        # real prose: long enough, ends like a sentence (video-title/"Books:" lines do not)
        if len(t) >= 60 and t[-1] in ".。!?！？" and t[:1] not in "🎥📺▶🎬" and not t.startswith(("Books", "書籍")):
            return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0].rstrip(",.;:、。") + "…"
    t = strip_html(fallback_html)
    return t[:limit]


def yt_title_ref(content_html):
    """Title of the YouTube version the post itself announces ("🎥 ..." line + next paragraph)."""
    paras = [strip_html(p) for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", content_html or "")[:6]]
    for i, t in enumerate(paras[:-1]):
        if t[:1] == "🎥" and paras[i + 1] and len(paras[i + 1]) > 10 and paras[i + 1][-1] not in "：:":
            return paras[i + 1]
    return None


def parse_blog_feed(xml_bytes, lang):
    ns = {"c": "http://purl.org/rss/1.0/modules/content/"}
    out = []
    for it in ET.fromstring(xml_bytes).iter("item"):
        link = (it.findtext("link") or "").strip()
        title = strip_html(it.findtext("title") or "")
        pub = it.findtext("pubDate")
        if not (safe_url(link, BLOG_HOSTS) and title and pub):
            log.warning("skip malformed blog item: %r", link)
            continue
        when = email.utils.parsedate_to_datetime(pub).astimezone(dt.timezone.utc)
        content = it.findtext("c:encoded", namespaces=ns)
        slug = urllib.parse.unquote(urllib.parse.urlparse(link).path.rstrip("/").split("/")[-1])
        cats = [strip_html(c.text or "") for c in it.findall("category")]
        out.append({"lang": lang, "slug": slug, "title": title, "url": link, "when": when,
                    "desc": summarize(content, it.findtext("description")), "yt": yt_title_ref(content),
                    "cats": [c for c in cats if c]})
    return out


def fetch_og_image(page_url):
    """Featured (og:image) image of a blog post; None on any problem."""
    try:
        t = http_get(page_url, timeout=15, retries=2).decode("utf-8", "ignore")
    except RuntimeError:
        return None
    m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', t)
    if not m:
        return None
    u = html.unescape(m.group(1))
    u = re.sub(r"-\d+x\d+(\.\w+)$", r"\1", u)   # full-size instead of WP thumbnail
    if not (safe_url(u, BLOG_HOSTS | {"i0.wp.com"}) and u.startswith("https://")):
        return None
    pu = urllib.parse.urlparse(u)
    if pu.hostname in BLOG_HOSTS and not pu.query:       # resized copy via the site's image CDN
        u = "https://i0.wp.com/%s%s?w=640&ssl=1" % (pu.hostname, pu.path)
    return u


def topics_from(cats):
    return [AREA_BY_NAME[_NORM(c)] for c in cats if _NORM(c) in AREA_BY_NAME]


def build_blog_items(entries):
    """Pair EN/JA only when slugs are identical and published within one hour."""
    en = {e["slug"]: e for e in entries if e["lang"] == "en"}
    ja = {e["slug"]: e for e in entries if e["lang"] == "ja"}
    items = []
    for slug in sorted(set(en) | set(ja)):
        a, b = en.get(slug), ja.get(slug)
        if a and b and abs((a["when"] - b["when"]).total_seconds()) > 3600:
            items += [one_blog(a, None), one_blog(None, b)]   # same slug but not provably same post
            items[-1]["id"] = "blog:ja:" + slug
            items[-2]["id"] = "blog:en:" + slug
            continue
        items.append(one_blog(a, b))
    return items


def one_blog(a, b):
    base = a or b
    topics = sorted(set(topics_from((a or {}).get("cats", []) + (b or {}).get("cats", []))))
    it = {"id": "blog:" + base["slug"], "type": "essay",
          "title": a["title"] if a else base["title"],
          "title_ja": b["title"] if b else None,
          "description": a["desc"] if a else None,
          "description_ja": b["desc"] if b else None,
          "published_at": min(x["when"] for x in (a, b) if x).astimezone(JST).strftime("%Y-%m-%d"),
          "published_ts": min(x["when"] for x in (a, b) if x).strftime("%Y-%m-%dT%H:%M:%SZ"),
          "yt_refs": {k: x["yt"] for k, x in (("en", a), ("ja", b)) if x and x.get("yt")},
          "updated_at": None, "image": None,
          "url_en": a["url"] if a else None, "url_ja": b["url"] if b else None,
          "research_topics": topics, "related_links": [],
          "featured": False, "pinned": False, "priority": 0, "status": "published",
          "featured_from": None, "featured_until": None,
          "categories": sorted(set((a or {}).get("cats", []) + (b or {}).get("cats", [])))}
    if not a:  # Japanese-only: title is Japanese
        it["title"], it["title_ja"], it["description"] = b["title"], b["title"], b["desc"]
    return it


def parse_youtube(xml_bytes):
    ns = {"a": "http://www.w3.org/2005/Atom", "y": "http://www.youtube.com/xml/schemas/2015"}
    vids = []
    for e in ET.fromstring(xml_bytes).findall("a:entry", ns):
        vid = (e.findtext("y:videoId", namespaces=ns) or "").strip()
        title = strip_html(e.findtext("a:title", namespaces=ns) or "")
        raw = (e.findtext("a:published", namespaces=ns) or "")
        try:
            ts = dt.datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
        except ValueError:
            ts = None
        pub = ts.astimezone(JST).strftime("%Y-%m-%d") if ts else ""
        if not (re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) and title and _is_date(pub)):
            log.warning("skip malformed video entry %r", vid)
            continue
        lang = "ja" if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", title) else "en"
        vids.append({"id": vid, "title": title, "date": pub, "lang": lang, "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "udate": ts.strftime("%Y-%m-%d") if ts else pub})
    return vids


def video_item(en=None, ja=None):
    base = en or ja
    ids = [v["id"] for v in (en, ja) if v]
    thumb = "https://img.youtube.com/vi/%s/hqdefault.jpg" % (en or ja)["id"]
    return {"id": "video:" + base["id"], "type": "video",
            "title": en["title"] if en else ja["title"],
            "title_ja": ja["title"] if ja else None,
            "description": None, "description_ja": None,
            "published_at": min(v["date"] for v in (en, ja) if v), "updated_at": None,
            "published_ts": min(v["ts"] for v in (en, ja) if v and v.get("ts")) if any(v.get("ts") for v in (en, ja) if v) else None,
            "image": thumb,
            "url_en": "https://www.youtube.com/watch?v=" + en["id"] if en else None,
            "url_ja": "https://www.youtube.com/watch?v=" + ja["id"] if ja else None,
            "video_ids": {"en": en["id"] if en else None, "ja": ja["id"] if ja else None},
            "research_topics": [], "related_links": [],
            "featured": False, "pinned": False, "priority": 0, "status": "published",
            "featured_from": None, "featured_until": None}


def video_ids_of(it):
    """{'en': id, 'ja': id} of a stored item; falls back to the URL when video_ids lost a language."""
    ids = {}
    for lang in ("en", "ja"):
        vid = (it.get("video_ids") or {}).get(lang)
        if not vid:
            m = re.search(r"[?&]v=([A-Za-z0-9_-]{11})", it.get("url_" + lang) or "")
            vid = m.group(1) if m else None
        ids[lang] = vid
    return ids


def build_video_items(vids, blog_items=(), existing=()):
    """Pair EN/JA videos only on formal evidence:
    1. an EN+JA blog post pair announcing both videos by exact title ("YouTube version" line);
    2. otherwise a UTC day holding exactly one EN and one JA video.  Never guess beyond that."""
    by_title = {_norm_title(v["title"]): v for v in vids}
    used, items = set(), []
    # 0. a pair already stored is authoritative, also when only one half is still in the feed
    by_id = {v["id"]: v for v in vids}
    for old in existing:
        ids = video_ids_of(old)
        if ids["en"] and ids["ja"]:
            en, ja = by_id.get(ids["en"]), by_id.get(ids["ja"])
            if (en or ja) and not ({ids["en"], ids["ja"]} & used):
                used |= {ids["en"], ids["ja"]}
                items.append(video_item(en, ja))
    for b in blog_items:
        refs = b.get("yt_refs") or {}
        en, ja = by_title.get(_norm_title(refs.get("en"))), by_title.get(_norm_title(refs.get("ja")))
        if en and ja and en["lang"] == "en" and ja["lang"] == "ja" and not ({en["id"], ja["id"]} & used):
            used |= {en["id"], ja["id"]}
            items.append(video_item(en, ja))
    by_date = {}
    for v in vids:
        if v["id"] not in used:
            by_date.setdefault(v.get("udate", v["date"]), []).append(v)
    for d, vs in by_date.items():
        en = [v for v in vs if v["lang"] == "en"]
        ja = [v for v in vs if v["lang"] == "ja"]
        if len(en) == 1 and len(ja) == 1:
            items.append(video_item(en[0], ja[0]))
        else:
            items += [video_item(en=v) for v in en] + [video_item(ja=v) for v in ja]
    return items


def keep_stored(old, new):
    """Fill `new` from `old` so that a shorter or one-language feed never erases stored information."""
    lost_en = bool(old.get("url_en")) and not new.get("url_en")
    lost_ja = bool(old.get("url_ja")) and not new.get("url_ja")
    topics = sorted(set(new.get("research_topics") or []) | set(old.get("research_topics") or []))
    categories = sorted(set(new.get("categories") or []) | set(old.get("categories") or []))
    refs = {**(old.get("yt_refs") or {}), **{k: v for k, v in (new.get("yt_refs") or {}).items() if v}}
    ids = None
    if "video" in (old.get("type"), new.get("type")):
        ids = video_ids_of(old)
        ids.update({k: v for k, v in video_ids_of(new).items() if v})
    for k, v in old.items():
        if new.get(k) in (None, "", [], {}):
            new[k] = v
    if lost_en:    # what is left in the feed is Japanese: keep the English-facing fields
        for k in ("title", "description", "image"):
            if old.get(k):
                new[k] = old[k]
    if lost_en or lost_ja:
        for k in ("published_at", "published_ts", "updated_at"):
            if old.get(k):
                new[k] = old[k]
    for f in ("topic_id", "weekly_research_topics", "weekly_related_links", "display_title", "display_title_ja", "short_description", "short_description_ja",
              "featured", "pinned", "priority", "featured_from", "featured_until", "status", "related_links"):
        if f in old or f in new:
            new[f] = old.get(f, new.get(f))   # manual overrides applied in-file survive refresh
    new["research_topics"] = topics
    if categories:
        new["categories"] = categories
    if refs:
        new["yt_refs"] = refs
    if ids:
        new["video_ids"] = ids
    new["id"] = old["id"]   # ids stay stable once published


def merge(existing, fresh, key_ids):
    """Idempotent merge: new data updates, previously known information is retained."""
    merged = {i["id"]: i for i in existing}
    owner = {}
    for it in merged.values():
        for k in key_ids(it):
            owner[k] = it["id"]
    for it in fresh:
        wanted = it["id"]
        hits = []
        for k in key_ids(it):
            if owner.get(k) in merged and owner[k] not in hits:
                hits.append(owner[k])
        for hit in sorted(hits, key=lambda h: h == wanted):   # two stored halves collapse into one
            keep_stored(merged.pop(hit), it)
        merged[it["id"]] = it
        for k in key_ids(it):
            owner[k] = it["id"]
    out = sorted(merged.values(), key=lambda x: (x["published_at"] or "", x["id"]), reverse=True)
    return out[:MAX_STORED]


def blog_keys(it):
    return [it["id"]] + [u for u in (it.get("url_en"), it.get("url_ja")) if u]


def video_keys(it):
    return [v for v in video_ids_of(it).values() if v] or [it["id"]]


def write_json(path, doc, dry):
    new = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    def strip(s):
        return re.sub(r'"fetched_at": "[^"]*"', "", s)
    if strip(old) == strip(new):
        log.info("%s: no changes", path.name)
        return False
    old_ids = {i["id"] for i in json.loads(old or '{"items":[]}')["items"]}
    new_ids = {i["id"] for i in doc["items"]}
    log.info("%s: +%d new, -%d dropped, %d total%s", path.name, len(new_ids - old_ids),
             len(old_ids - new_ids), len(new_ids), " (dry-run, not written)" if dry else "")
    for i in sorted(new_ids - old_ids):
        log.info("   + %s", i)
    if not dry:
        path.write_text(new, encoding="utf-8")
    return True


def cmd_fetch(args):
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    problems = []   # published data stays safe; these only make the scheduled run report a failure
    # ---- blog: each language is independent; a failed one keeps its stored data
    path = DATA / "latest-blog.json"
    existing = json.loads(path.read_text(encoding="utf-8"))["items"]
    entries = []
    for lang, url in BLOG_FEEDS.items():
        try:
            got = parse_blog_feed(http_get(url), lang)
            if not got:
                raise RuntimeError("no usable items in feed")
        except (RuntimeError, ET.ParseError, ValueError) as ex:
            problems.append("blog feed %s unavailable: %s" % (lang, ex))
            continue
        known = {i.get("url_" + lang) for i in existing} - {None}
        if known and not known & {e["url"] for e in got}:
            problems.append("possible missed items: blog %s feed shares nothing with stored data" % lang)
        entries += got
    if entries:
        fresh = build_blog_items(entries)
        have = {i["id"]: i.get("image") for i in existing}
        for it in fresh[:12]:
            if not have.get(it["id"]):
                src = it.get("url_en") or it.get("url_ja")
                it["image"] = fetch_og_image(src)
        write_json(path, {"fetched_at": now, "source": "https://deus-ex-machina-ism.com/",
                          "items": merge(existing, fresh, blog_keys)}, args.dry_run)
    # ---- youtube
    blog_for_pairing = json.loads(path.read_text(encoding="utf-8"))["items"]
    path = DATA / "latest-videos.json"
    existing = json.loads(path.read_text(encoding="utf-8"))["items"]
    try:
        vids = parse_youtube(http_get(YT_FEED))
        if not vids:
            raise RuntimeError("empty YouTube feed")
        known = {v for i in existing for v in video_ids_of(i).values() if v}
        if known and not known & {v["id"] for v in vids}:
            problems.append("possible missed items: YouTube feed shares nothing with stored data")
        write_json(path, {"fetched_at": now, "source": "https://www.youtube.com/channel/" + YT_CHANNEL_ID,
                          "items": merge(existing, build_video_items(vids, blog_for_pairing, existing), video_keys)},
                   args.dry_run)
    except (RuntimeError, ET.ParseError) as ex:
        problems.append("YouTube feed unavailable: %s" % ex)
    for msg in problems:
        log.error(msg)
    report = getattr(args, "report", None)
    if report:
        Path(report).write_text("".join(m.replace("\n", " ") + "\n" for m in problems), encoding="utf-8")
    return 0  # publish what was fetched; the workflow reports the problems afterwards


# ----------------------------------------------------------------- selection
def in_window(it, today):
    f, u = it.get("featured_from"), it.get("featured_until")
    return (not f or f[:10] <= today) and (not u or today <= u[:10])


def rank(it):
    return (bool(it.get("pinned")), bool(it.get("featured")), it.get("priority", 0), it.get("published_at") or "",
            it.get("published_ts") or "")


def select_home(items, today):
    live = [i for i in items if i["status"] == "published" and in_window(i, today)]
    def pick(typ, manual_only=False):
        c = [i for i in live if i["type"] == typ and i.get("group") != "introductory"]
        if manual_only:
            c = [i for i in c if i.get("pinned") or i.get("featured")]
        return max(c, key=rank) if c else None
    return [x for x in (pick("essay"), pick("video"), pick("book", True)) if x]


# ----------------------------------------------------------------- rendering
E = lambda s: html.escape(str(s), quote=True)


def fmt_date(d):
    if not d:
        return ""
    return dt.date.fromisoformat(d[:10]).strftime("%b %-d, %Y")


def has_cjk(s):
    return bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s or ""))


def ext(u):
    return ' target="_blank" rel="noopener noreferrer"' if u.startswith("http") else ""


def link_row(it):
    parts = []
    if it.get("url_en"):
        parts.append('<a href="%s"%s>%s</a>' % (E(it["url_en"]), ext(it["url_en"]),
                     "English" if it["type"] != "book" else "English edition"))
    if it.get("url_ja"):
        parts.append('<a href="%s"%s lang="ja">%s</a>' % (E(it["url_ja"]), ext(it["url_ja"]),
                     "日本語" if it["type"] != "book" else "日本語版"))
    for rl in it.get("related_links") or []:
        parts.append('<a href="%s"%s>%s</a>' % (E(rl["url"]), ext(rl["url"]), E(rl["label"])))
    return parts


def topic_links(it, limit=3):
    out = []
    for t in (it.get("research_topics") or [])[:limit]:
        if t in AREAS:
            out.append('<a href="/research/%s/">%s</a>' % (t, E(AREAS[t])))
    return out


def pick_text(it, base, ja_only=False):
    """display_* / short_* override the official title/description on the homepage only."""
    if ja_only:
        return it.get("display_title_ja" if base == "title" else "short_description_ja") or \
            it.get("title_ja" if base == "title" else "description_ja") or ""
    if base == "title":
        return it.get("display_title") or it["title"]
    return it.get("short_description") or it.get("description") or it.get("description_ja") or ""


def load_site():
    try:
        return json.loads((DATA / "site-config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def site_config():
    """Featured Essay shared image config (None if missing/invalid/file absent)."""
    try:
        c = load_site()["featured_essay_image"]
        ok = (safe_url(c["image"]) and safe_url(c["link"]) and c["alt"] and c["label"]
              and (c["image"].startswith("http") or (ROOT / c["image"].lstrip("/")).is_file()))
        return c if ok else None
    except (KeyError, TypeError):
        return None


def card_media(it, href):
    if it["type"] == "essay":
        c = site_config()
        if c:   # shared image: never overwritten by RSS/og:image; click goes to the blog home
            return ('<a class="wn-media wn-shot" href="%s"%s aria-label="%s"><img src="%s" alt="%s" '
                    'loading="lazy" width="1200" height="675"></a>'
                    % (E(c["link"]), ext(c["link"]), E(c["label"]), E(c["image"]), E(c["alt"])))
    typ = it["type"]
    cls = "wn-media wn-" + ("video" if typ == "video" else "cover" if typ == "book" else "essay")
    if it.get("image"):
        inner = ('<img src="%s" alt="%s" loading="lazy" width="%d" height="%d" '
                 'onerror="this.parentNode.classList.add(\'wn-noimg\');this.remove()">'
                 % (E(it["image"]), E(("Cover of " + it["title"]) if typ == "book" else ""),
                    320 if typ == "book" else 480, 512 if typ == "book" else 270))
    else:
        inner = '<span class="wn-fallback" aria-hidden="true">%s</span>' % E(pick_text(it, "title")
                                                                           if typ == "book" else TYPE_LABEL[typ])
    if typ == "video":
        inner += '<span class="wn-play" aria-hidden="true"></span>'
    if href:
        return ('<a class="%s" href="%s"%s tabindex="-1" aria-hidden="true">%s</a>' % (cls, E(href), ext(href), inner))
    return '<div class="%s" aria-hidden="true">%s</div>' % (cls, inner)


def render_card(it):
    ja_only = not it.get("url_en") and it.get("url_ja") and it["type"] != "book"
    title = pick_text(it, "title", ja_only)
    desc = (it.get("short_description_ja") or it.get("description_ja") or "") if ja_only else \
        (it.get("short_description") or it.get("description") or it.get("description_ja") or "")
    href = it.get("url_en") or it.get("url_ja")
    h = ['<article class="card wn-card wn-%s">' % it["type"], card_media(it, href if it["type"] == "video" else None),
         '<div class="wn-body">', '<div class="kicker">%s</div>' % E(TYPE_LABEL[it["type"]]),
         '<h3%s>%s</h3>' % (' lang="ja"' if has_cjk(title) else "", E(title))]
    if desc:
        h.append('<p class="wn-desc"%s>%s</p>' % (' lang="ja"' if has_cjk(desc) else "", E(desc)))
    meta = []
    if it.get("published_at"):
        meta.append('<time datetime="%s">%s</time>' % (E(it["published_at"][:10]), E(fmt_date(it["published_at"]))))
    if it.get("facts"):
        meta.append(" · ".join(E(f) for f in it["facts"][:3]))
    meta += topic_links(it, 2)
    if meta:
        h.append('<div class="wn-meta">%s</div>' % ' <span aria-hidden="true">·</span> '.join(meta))
    links = link_row(it)
    if links:
        h.append('<div class="wn-links">%s</div>' % "".join(links))
    h.append("</div></article>")
    return "\n".join(h)


WEEKLY_DEFAULTS = {"enabled": True, "days": 7, "max_topics": 7, "title": "This Week at Chinoba",
                   "timezone": "Asia/Tokyo"}
WEEK_TYPE_ORDER = ["essay", "video", "book", "research_update", "demo", "talk", "technical_note", "open_source"]
WEEK_LABEL = {"essay": "Essay", "video": "Video", "book": "Publication", "research_update": "Research update",
              "demo": "Demo", "talk": "Talk", "technical_note": "Technical note", "open_source": "Open source"}


def weekly_cfg():
    cfg = dict(WEEKLY_DEFAULTS)
    cfg.update({k.replace("weekly_summary_", ""): v for k, v in (load_site().get("weekly") or {}).items()})
    return cfg


def jst_today():
    return dt.datetime.now(JST).date().isoformat()


def week_window(today, days):
    end = dt.date.fromisoformat(today)
    return end - dt.timedelta(days=days - 1), end


def fmt_period(start, end):
    if start.year == end.year and start.month == end.month:
        return "%s %d\u2013%d, %d" % (end.strftime("%B"), start.day, end.day, end.year)
    if start.year == end.year:
        return "%s %d \u2013 %s %d, %d" % (start.strftime("%B"), start.day, end.strftime("%B"), end.day, end.year)
    return "%s %d, %d \u2013 %s %d, %d" % (start.strftime("%B"), start.day, start.year, end.strftime("%B"), end.day, end.year)


def _norm_title(t):
    return re.sub(r"[\W_]+", "", (t or "").lower())


def auto_short_title(title):
    first = re.split(r"\s+[\u2014\u2013|\uff5c]\s+|\s*[\u2014\uff5c]\s*|\uff5c", title)[0].strip()
    return first if len(first) >= 12 else title


def short_sentences(text, limit=200):
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    m = list(re.finditer(r"[.!?\u3002]\s", cut))
    return cut[: m[-1].end()].strip() if m else cut.rsplit(" ", 1)[0].rstrip(",.;:") + "\u2026"


def group_week(items, start, end):
    """Group published items of the window into topics.
    Link priority: explicit topic_id -> the post's own announced YouTube title (formal correspondence).
    Never grouped by date proximity."""
    cand = [i for i in items if i["status"] == "published" and i.get("group") != "introductory"
            and i.get("published_at") and start.isoformat() <= i["published_at"][:10] <= end.isoformat()]
    parent = {i["id"]: i["id"] for i in cand}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a, b):
        parent[find(a)] = find(b)
    by_tid = {}
    for i in cand:
        if i.get("topic_id"):
            by_tid.setdefault(i["topic_id"], []).append(i["id"])
    for ids in by_tid.values():
        for x in ids[1:]:
            union(ids[0], x)
    vids = {}
    for i in cand:
        if i["type"] == "video":
            for t in (i["title"], i.get("title_ja")):
                if t:
                    vids[_norm_title(t)] = i["id"]
    for i in cand:
        for t in (i.get("yt_refs") or {}).values():
            if _norm_title(t) in vids:
                union(i["id"], vids[_norm_title(t)])
    groups = {}
    for i in cand:
        groups.setdefault(find(i["id"]), []).append(i)
    return list(groups.values())


def week_topic(members):
    members = sorted(members, key=lambda m: (WEEK_TYPE_ORDER.index(m["type"]) if m["type"] in WEEK_TYPE_ORDER else 99, m["id"]))
    lead = members[0]
    title = next((m["display_title"] for m in members if m.get("display_title")), None) or auto_short_title(lead["title"])
    summ = next((m["short_description"] for m in members if m.get("short_description")), None) or \
        next((short_sentences(m["description"]) for m in members if m.get("description")), "")
    areas = []
    for m in members:
        areas += [a for a in (m.get("weekly_research_topics") or m.get("research_topics") or []) if a in AREAS and a not in areas]
    links = []
    def add(label, url, ja=False):
        if url:
            links.append((label, url, ja))
    for m in members:
        t = m["type"]
        if t == "essay":
            add("Read in English", m.get("url_en")); add("\u65e5\u672c\u8a9e\u3067\u8aad\u3080", m.get("url_ja"), True)
        elif t == "video":
            add("Watch in English", m.get("url_en")); add("\u65e5\u672c\u8a9e\u3067\u898b\u308b", m.get("url_ja"), True)
        elif t == "book":
            add("View Publication", m.get("url_en")); add("\u65e5\u672c\u8a9e\u7248", m.get("url_ja"), True)
        else:
            add("View update", m.get("url_en")); add("\u65e5\u672c\u8a9e\u3067\u8aad\u3080", m.get("url_ja"), True)
    if areas:
        add("Related Research", "/research/%s/" % areas[0])
    seen = {u for _, u, _ in links}
    for m in members:
        for rl in (m.get("weekly_related_links") or m.get("related_links") or []):
            if rl["url"] not in seen:
                seen.add(rl["url"])
                add("View Case Study" if "/case-study/" in rl["url"] else rl["label"], rl["url"])
    return {"date": max(m["published_at"][:10] for m in members), "types": [m["type"] for m in members],
            "title": title, "summary": summ, "links": links, "areas": areas,
            "ids": [m["id"] for m in members] + [m["topic_id"] for m in members if m.get("topic_id")]}


def week_topics(items, today, cfg):
    start, end = week_window(today, int(cfg["days"]))
    topics = [week_topic(g) for g in group_week(items, start, end)]
    return sorted(topics, key=lambda t: (t["date"], t["title"]), reverse=True)


def load_manual_summary():
    try:
        return json.loads((DATA / "weekly-summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def week_overview(topics, today):
    m = load_manual_summary()
    if m and m.get("overview_en") and m.get("period_start", "") <= today <= m.get("period_end", ""):
        return m["overview_en"]
    if not topics:
        return ""
    n = {}
    for t in topics:
        for ty in set(t["types"]):
            n[ty] = n.get(ty, 0) + sum(1 for x in t["types"] if x == ty)
    parts = []
    for ty, noun in (("essay", "essay"), ("video", "video"), ("book", "publication")):
        if n.get(ty):
            parts.append("%d %s%s" % (n[ty], noun, "" if n[ty] == 1 else "s"))
    rest = sum(v for k, v in n.items() if k not in ("essay", "video", "book"))
    if rest:
        parts.append("%d other update%s" % (rest, "" if rest == 1 else "s"))
    areas = {}
    for t in topics:
        for a in t["areas"]:
            areas[a] = areas.get(a, 0) + 1
    top = [AREAS[a] for a, _ in sorted(areas.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    s1 = "In the past seven days Chinoba published %s" % " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)
    s1 += (", touching on %s." % ", ".join(top)) if top else "."
    return s1 + " Topics: " + "; ".join(t["title"] for t in topics[:3]) + "."


def order_by_manual(topics, today):
    m = load_manual_summary()
    if m and m.get("featured_topic_ids") and m.get("period_start", "") <= today <= m.get("period_end", ""):
        want = set(m["featured_topic_ids"])
        return sorted(topics, key=lambda t: 0 if want & set(t["ids"]) else 1)   # stable: date order kept inside
    return topics


def render_week_item(t):
    links = "".join('<a href="%s"%s%s>%s</a>' % (E(u), ext(u), ' lang="ja"' if ja else "", E(l)) for l, u, ja in t["links"])
    types = " \u00b7 ".join(WEEK_LABEL[x] for x in dict.fromkeys(t["types"]))
    return ('<li><div class="wn-wk-meta"><time datetime="%s">%s</time><span class="wn-wk-type">%s</span></div>'
            '<div class="wn-wk-main"><h5%s>%s</h5>%s%s</div></li>'
            % (E(t["date"]), E(dt.date.fromisoformat(t["date"]).strftime("%b %-d")), E(types),
               ' lang="ja"' if has_cjk(t["title"]) else "", E(t["title"]),
               ('<p>%s</p>' % E(t["summary"])) if t["summary"] else "",
               ('<div class="wn-wk-links">%s</div>' % links) if links else ""))


def render_week(items, today, fresh=True, for_hash=False):
    cfg = weekly_cfg()
    if not cfg.get("enabled"):
        return ""
    start, end = week_window(today, int(cfg["days"]))
    topics = order_by_manual(week_topics(items, today, cfg), today)
    shown, extra = topics[: int(cfg["max_topics"])], max(0, len(topics) - int(cfg["max_topics"]))
    period = "" if for_hash else '<span class="wn-period">%s</span>' % E(fmt_period(start, end))
    out = ['  <section class="wn-week" aria-labelledby="wn-week-title">',
           '    <div class="wn-week-head"><h4 id="wn-week-title">%s</h4>%s</div>' % (E(cfg["title"]), period)]
    if shown:
        out.append('    <p class="wn-overview">%s</p>' % E(week_overview(topics, today)))
        out.append('    <ol class="wn-week-list">\n%s\n    </ol>' % "\n".join(render_week_item(t) for t in shown))
        if extra:
            out.append('    <p class="wn-week-extra"><a href="/updates/">%d more this week in Updates \u2192</a></p>' % extra)
    else:
        out.append('    <p class="wn-overview">%s <a href="/updates/">Browse the archive \u2192</a></p>' % (
            "No new essays, videos or publications in the past seven days." if fresh
            else "Recent updates are available in the archive."))
    out.append("  </section>")
    return "\n".join(out)


def feeds_fresh(today):
    """False if the stored feed data is stale (fetching has been failing), so 'nothing new' is not claimed."""
    ok = False
    for name in AUTO:
        try:
            f = json.loads((DATA / name).read_text(encoding="utf-8")).get("fetched_at")
            if f and (dt.date.fromisoformat(today) - dt.date.fromisoformat(f[:10])).days <= 3:
                ok = True
        except (OSError, ValueError):
            pass
    return ok


def render_section(items, today, updated_on=None, fresh=True, for_hash=False):
    cards = select_home(items, today)
    stamp = ('<span class="wn-updated">Updated <time datetime="%s">%s</time></span>'
             % (E(updated_on), E(fmt_date(updated_on)))) if updated_on else ""
    out = ['<div class="whats-new" aria-labelledby="whats-new-label">',
           '  <div class="wn-head"><h3 class="further-reading-title" id="whats-new-label">What\'s New at Chinoba</h3>%s</div>' % stamp,
           '  <p class="further-reading-desc">Explore our latest ideas, publications, and experiments in intelligence, decision-making, and AI.</p>',
           '  <div class="wn-grid">', "\n".join(render_card(c) for c in cards), "  </div>"]
    wk = render_week(items, today, fresh, for_hash)
    if wk:
        out.append(wk)
    out += ['  <div class="wn-more">',
            '    <a href="/updates/">View All Updates \u2192</a>',
            '    <a href="/library/">Explore All Publications \u2192</a>',
            '    <a href="#research">Explore More Research \u2192</a>', "  </div>", "</div>"]
    return "\n".join(out)


START, END = "<!-- WHATS-NEW:START (generated by scripts/update_content.py; do not edit by hand) -->", "<!-- WHATS-NEW:END -->"
A_START, A_END = START.replace("WHATS-NEW", "ARCHIVE"), END.replace("WHATS-NEW", "ARCHIVE")


def splice(text, start, end, body):
    pat = re.compile(re.escape(start.split(" (")[0]) + r".*?" + re.escape(end), re.S)
    if not pat.search(text):
        raise SystemExit("markers not found: " + start)
    return pat.sub(lambda m: start + "\n" + body + "\n" + end, text, count=1)


def render_archive(items):
    rows = sorted([i for i in items if i["status"] in ("published", "archived")
                   and i.get("published_at") and i.get("group") != "introductory"],
                  key=lambda i: (i["published_at"], i["id"]), reverse=True)
    books = [i for i in items if i["type"] == "book" and i["status"] == "published"]
    out, month = [], None
    for it in rows:
        m = it["published_at"][:7]
        if m != month:
            if month: out.append("</ul></section>")
            month = m
            out.append('<section class="ar-month"><h2>%s</h2><ul>' % E(dt.date.fromisoformat(m + "-01").strftime("%B %Y")))
        title = it["title"]
        links = link_row(it)
        tl = topic_links(it, 4)
        out.append('<li><span class="ar-type">%s</span><div><div class="ar-title">%s</div>'
                   '<div class="ar-meta"><time datetime="%s">%s</time>%s</div>'
                   '<div class="ar-links">%s</div></div></li>'
                   % (E(ARCHIVE_LABEL[it["type"]]), E(title), E(it["published_at"][:10]), E(fmt_date(it["published_at"])),
                      "".join(' · ' + t for t in tl), "".join(links)))
    if month: out.append("</ul></section>")
    if books:
        out.append('<section class="ar-month"><h2>Publications</h2><ul>')
        for b in sorted(books, key=lambda i: -i.get("priority", 0)):
            out.append('<li><span class="ar-type">Book</span><div><div class="ar-title">%s</div>'
                       '<div class="ar-links">%s</div></div></li>' % (E(b["title"]), "".join(link_row(b)) or
                       '<a href="/library/">Library</a>'))
        out.append("</ul></section>")
    return "\n".join(out)


STATE = DATA / "whats-new-state.json"


def cmd_render(args):
    import hashlib
    items, _ = load_all()
    today = args.today or jst_today()
    fresh = feeds_fresh(today)
    body = render_section(items, today, None, fresh, for_hash=True)   # without dates/period
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if state.get("hash") != digest:                        # content really changed
        state = {"hash": digest, "updated_on": today}
        if not args.dry_run:
            STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        log.info("What's New content changed; updated_on=%s", today)
    section = render_section(items, today, state["updated_on"], fresh)
    idx = ROOT / "index.html"
    new = splice(idx.read_text(encoding="utf-8"), START, END, section)
    arc = ROOT / "updates" / "index.html"
    new_arc = splice(arc.read_text(encoding="utf-8"), A_START, A_END, render_archive(items))
    for p, txt in ((idx, new), (arc, new_arc)):
        if p.read_text(encoding="utf-8") == txt:
            log.info("%s: no changes", p.relative_to(ROOT))
        elif args.dry_run:
            log.info("%s: would change (dry-run)", p.relative_to(ROOT))
        else:
            p.write_text(txt, encoding="utf-8")
            log.info("%s: updated", p.relative_to(ROOT))
    return 0


def validate_weekly():
    errs = []
    m = load_manual_summary()
    if (DATA / "weekly-summary.json").exists() and m is None:
        errs.append("weekly-summary.json: cannot parse")
    elif m:
        for k in ("period_start", "period_end"):
            if not _is_date(m.get(k)):
                errs.append("weekly-summary.json: '%s' must be a date" % k)
        if not isinstance(m.get("overview_en", ""), str):
            errs.append("weekly-summary.json: overview_en must be a string")
    cfg = weekly_cfg()
    if not (isinstance(cfg["days"], int) and 1 <= cfg["days"] <= 31 and isinstance(cfg["max_topics"], int) and cfg["max_topics"] >= 1):
        errs.append("site-config.json: weekly days (1-31) / max_topics (>=1) invalid")
    return errs


def cmd_validate(args):
    _, errs = load_all(strict=False)
    errs += validate_weekly()
    for e in errs:
        print("ERROR", e)
    print("validation: %s" % ("FAILED (%d)" % len(errs) if errs else "ok"))
    return 1 if errs else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["fetch", "validate", "render", "all"])
    ap.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    ap.add_argument("--report", help="write fetch problems to this file (empty when all is well)")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD) for featured windows")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(levelname)s %(message)s")
    rc = 0
    if a.command in ("fetch", "all"):
        rc |= cmd_fetch(a)
    if a.command in ("validate", "all"):
        rc |= cmd_validate(a)
    if rc == 0 and a.command in ("render", "all"):
        rc |= cmd_render(a)
    return rc


if __name__ == "__main__":
    sys.exit(main())
