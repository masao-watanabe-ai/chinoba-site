# What's New — test report (2026-12-20)

- Unit tests: `python3 -m unittest discover -s tests` — 26 run, 26 passed (after the visual redesign), 0 failed, 0 skipped
  (pairing, no-guess pairing, host allow-list, summary extraction, merge idempotency, validation,
  pinned/featured/priority/window/status selection, escaping, feed-failure and empty-feed fallback).
- Live fetch (blog EN+JA RSS, YouTube channel RSS): succeeded; second run reported "no changes" (idempotent).
- Browser check: Chromium (headless) at 1440 / 768 / 390 px — no horizontal scroll, no page errors, cards render.
- Chromium card heights: 449px x3 at 1440, 204px each at 768. NOT run: Firefox and WebKit (not installed; a cached older WebKit build did not start); full manual regression of
  every research page (only `index.html` and the new `updates/` page were changed); production check
  after deploy; Amazon product-page verification (Amazon served a CAPTCHA to automated requests).
