#!/usr/bin/env python3
"""Wait until chinoba.org serves the generated content that is on origin/main.

JSON must match byte for byte. For HTML only the generated block is compared, because
Cloudflare may inject its own markup (e.g. the Web Analytics script) elsewhere in the page.
"""
import argparse
import subprocess
import sys
import time
import urllib.request

import content_guard

FILES = {"index.html": "", "updates/index.html": "updates/", "data/latest-blog.json": "data/latest-blog.json",
         "data/latest-videos.json": "data/latest-videos.json", "data/whats-new-state.json": "data/whats-new-state.json"}


def from_main():
    subprocess.run(["git", "fetch", "--quiet", "origin", "main"], check=True)
    return {p: subprocess.run(["git", "show", "FETCH_HEAD:" + p], check=True, capture_output=True).stdout for p in FILES}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "chinoba.org-deploy-check/1.0", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def comparable(path, body):
    if path not in content_guard.PAGES:
        return body
    start, end = (m.encode("utf-8") for m in content_guard.PAGES[path])
    _, found_start, rest = body.partition(start)
    block, found_end, _ = rest.partition(end)
    return block if found_start and found_end else None


def verify(base, expected=from_main, get=fetch, attempts=30, delay=20, sleep=time.sleep):
    stale = list(FILES)
    for n in range(attempts):
        want, stale = expected(), []
        for path, route in FILES.items():
            try:
                got = comparable(path, get("%s/%s?check=%d" % (base, route, time.time())))
                if got is None or got != comparable(path, want[path]):
                    stale.append(path)
            except OSError as ex:
                stale.append("%s (%s)" % (path, ex))
        if not stale:
            print("deploy check: live site matches main", flush=True)
            return 0
        print("deploy check %d/%d: not yet live: %s" % (n + 1, attempts, ", ".join(stale)), flush=True)
        if n + 1 < attempts:
            sleep(delay)
    print("::error::chinoba.org does not match main: %s" % ", ".join(stale))
    return 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default="https://chinoba.org")
    sys.exit(verify(ap.parse_args().base))
