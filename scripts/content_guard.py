#!/usr/bin/env python3
"""Refuse to publish when a refresh would delete or degrade what is already published.

Compares the working tree with HEAD. Exit status 1 (with reasons) means: do not commit.
"""
import json
import re
import subprocess
import sys
import urllib.parse

import update_content as uc

AUTO = ["data/" + n for n in uc.AUTO]
PAGES = {"index.html": (uc.START, uc.END), "updates/index.html": (uc.A_START, uc.A_END)}
KEPT = ("title", "title_ja", "description", "description_ja", "image", "published_at")
JAPANESE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
LINK_HOSTS = {"essay": uc.BLOG_HOSTS, "video": uc.YT_HOSTS}
IMAGE_HOSTS = uc.BLOG_HOSTS | {"i0.wp.com", "img.youtube.com"}


def urls(it):
    return [it[k] for k in ("url_en", "url_ja") if it.get(k)]


def duplicated_urls(items):
    seen, dup = set(), set()
    for it in items:
        for u in set(urls(it)):
            (dup if u in seen else seen).add(u)
    return dup


def bad_url(value, hosts, relative_ok=False):
    if relative_ok and value.startswith("/assets/"):
        return not uc.safe_url(value)
    return not (uc.safe_url(value, hosts) and value.startswith("https://"))


def check_items(old, new):
    errs = []
    by_id = {i["id"]: i for i in new}
    by_url = {u: i for i in new for u in urls(i)}
    for o in old:
        n = by_id.get(o["id"]) or next((by_url[u] for u in urls(o) if u in by_url), None)
        if n is None:
            errs.append("%s: item would be removed" % o["id"])
            continue
        for k in ("url_en", "url_ja"):
            if o.get(k) and n.get(k) != o[k]:
                errs.append("%s: %s would be lost or replaced" % (o["id"], k))
        for k in KEPT:
            if o.get(k) and not n.get(k):
                errs.append("%s: %s would be emptied" % (o["id"], k))
        for lang, vid in (o.get("video_ids") or {}).items():
            if vid and (n.get("video_ids") or {}).get(lang) != vid:
                errs.append("%s: video_ids.%s would be lost or replaced" % (o["id"], lang))
        if o.get("url_en") and not JAPANESE.search(o.get("title") or "") and JAPANESE.search(n.get("title") or ""):
            errs.append("%s: English title would be replaced by a Japanese one" % o["id"])
    for u in sorted(duplicated_urls(new) - duplicated_urls(old)):
        errs.append("duplicate entry for %s" % u)
    before = {(i["id"], k): i.get(k) for i in old for k in ("url_en", "url_ja", "image")}
    for n in new:
        for k in ("url_en", "url_ja", "image"):
            v = n.get(k)
            if not v or v == before.get((n["id"], k)):
                continue
            image = k == "image"
            if bad_url(v, IMAGE_HOSTS if image else LINK_HOSTS.get(n.get("type"), set()), relative_ok=image):
                errs.append("%s: unexpected %s %r" % (n["id"], k, v))
    return errs


def outside_markers(text, start, end):
    head, sep, rest = text.partition(start)
    body, sep2, tail = rest.partition(end)
    return (head, tail) if sep and sep2 else None


def check_page(name, old, new):
    start, end = PAGES[name]
    a, b = outside_markers(old, start, end), outside_markers(new, start, end)
    if a is None or b is None or a != b:
        return ["%s: content outside the generated block would change" % name]
    return []


def head(path):
    return subprocess.run(["git", "show", "HEAD:" + path], cwd=uc.ROOT, check=True,
                          capture_output=True).stdout.decode("utf-8")


def main():
    old = [i for p in AUTO for i in json.loads(head(p))["items"]]
    new = [i for p in AUTO for i in json.loads((uc.ROOT / p).read_text(encoding="utf-8"))["items"]]
    errs = check_items(old, new)
    for name in PAGES:
        errs += check_page(name, head(name), (uc.ROOT / name).read_text(encoding="utf-8"))
    for e in errs:
        print("GUARD", e)
    print("guard: %s" % ("BLOCKED (%d)" % len(errs) if errs else "ok"))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
