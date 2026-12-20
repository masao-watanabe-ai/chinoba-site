# What's New — test report (2026-12-20)

- Unit tests: `python3 -m unittest discover -s tests` — 23 run, 23 passed, 0 failed, 0 skipped
  (pairing, no-guess pairing, host allow-list, summary extraction, merge idempotency, validation,
  pinned/featured/priority/window/status selection, escaping, feed-failure and empty-feed fallback).
- Live fetch (blog EN+JA RSS, YouTube channel RSS): succeeded; second run reported "no changes" (idempotent).
- Browser check: Chromium (headless) at 1440 / 768 / 390 px — no horizontal scroll, no page errors, cards render.
- NOT run: Firefox and WebKit (browsers not installed in the environment); full manual regression of
  every research page (only `index.html` and the new `updates/` page were changed); production check
  after deploy; Amazon product-page verification (Amazon served a CAPTCHA to automated requests).
