# What's New at Chinoba — content management

## Design
The homepage section **What's New at Chinoba** (replacing "Further Reading") shows three slots:
Featured Essay, Latest Video, New Publication. The former four introductory books sit
is no longer repeated on the homepage; all books (including the four introductory ones) are in `/library/`; past items in `/updates/`.

The site is static (Cloudflare Workers assets, no build step), so the section is **pre-rendered**
into `index.html` and `updates/index.html` between generated markers by `scripts/update_content.py`.
The browser never calls WordPress or YouTube. Do not hand-edit text between
`WHATS-NEW:START/END` or `ARCHIVE:START/END`; it is overwritten.

## Data files (`data/`)
| File | Edited by | Purpose |
|---|---|---|
| `featured-topics.json` | hand | curated essays/videos/other items (pinned, featured, drafts) |
| `publications.json` | hand | new books + `group: "introductory"` books |
| `latest-blog.json` | `fetch` | auto: blog RSS (EN `/en/feed/`, JA `/feed/`) |
| `latest-videos.json` | `fetch` | auto: YouTube channel RSS (`UCN9bCGioO2W6wzgVmmpmOzg`) |

Item fields: `id, type, title, title_ja, description, description_ja, published_at, updated_at, image,
url_en, url_ja, research_topics, related_links, featured, pinned, priority, status, featured_from,
featured_until` (+ optional `subtitle, author, facts, group, notes`). `type`: essay, video, book,
research_update, demo, talk, technical_note, open_source. `status`: draft | published | archived.
`research_topics` are slugs of `/research/<slug>/`. A missing `url_en`/`url_ja` simply hides that link.

## Homepage display fields
Optional `display_title`, `display_title_ja`, `short_description`, `short_description_ja` override the
official title/description on the homepage only (official titles are never changed). They survive
automatic refreshes of `latest-*.json`. Images: blog `og:image` is fetched automatically (resized via the
site image CDN), YouTube uses the video thumbnail with a play overlay, books use `image` (portrait cover,
centered, never cropped). "Updated <date>" next to the heading is stored in `data/whats-new-state.json`
and only changes when the rendered section content changes.

## Featured Essay shared image
The Featured Essay card shows a fixed screenshot of the English blog home page
(`assets/topics/blog-homepage-en.webp`, 1200x675), configured in `data/site-config.json`
(`featured_essay_image`: image, alt, link, label). Clicking the image opens the blog home; the title and
English/日本語 links still point to the current article. RSS refreshes never touch this file or image.
Per-article `og:image` is still fetched and used elsewhere (e.g. as fallback if the key/file is removed).
Re-capture manually (not part of the daily job; on failure the old image stays):
```
npm i --no-save playwright   # once
node scripts/capture_blog_homepage.js   # needs cwebp; PLAYWRIGHT_CHROMIUM=/path optional
```

## Selection rule (per slot)
Only `published` items inside `featured_from..featured_until` qualify. Ranking: **pinned → featured →
priority → newest**. The book slot only shows pinned/featured books (books are never auto-fetched).

## Recipes
- **Feature a blog post/video** (e.g. Confucius): edit its entry in `featured-topics.json`: set
  `url_en`/`url_ja`, `published_at`, `image` (YouTube: `https://img.youtube.com/vi/<id>/hqdefault.jpg`),
  `status: "published"`, `featured: true`, then `python3 scripts/update_content.py render`.
  The placeholders `essay-confucius-nine-reflections` and `video-confucius-nine-reflections` are `draft`
  (nothing was published as of 2026-12-20).
- **New book**: add to `publications.json` with `pinned: true`; un-pin the previous one (or lower `priority`).
  Only fill `url_en`/`url_ja` for editions that are actually on sale. A cover: put the file in
  `assets/publications/` and set `image` (otherwise a typographic cover is shown).
- **Unpin / end a feature**: `pinned: false`, or set `featured_until`, or `status: "archived"`
  (archived items stay on `/updates/`).
- **EN/JA pairs**: blog posts pair automatically only if the slug is identical and times are within
  1 hour; videos pair only when a date has exactly one EN and one JA video. Anything else is shown
  unpaired — for other pairs create a manual entry with both URLs.

## Commands
```
python3 scripts/update_content.py fetch --dry-run   # preview, writes nothing
python3 scripts/update_content.py all               # fetch + validate + render
python3 scripts/update_content.py validate | render [--today YYYY-MM-DD]
python3 -m unittest discover -s tests               # tests
python3 -m http.server 8000                         # local preview
```
Re-running is idempotent. Feed failure/empty response ⇒ existing data kept, exit code 0.

## Automation
`.github/workflows/content-refresh.yml` runs daily (and via *Run workflow*), runs tests, fetches,
validates, renders, checks only generated files changed, and opens/updates one PR
(`automation/content-refresh`). Needs repo setting *Actions → General → Allow GitHub Actions to create
pull requests*. No secrets are used. Merging to `main` triggers the existing deployment.

## Outage / rollback
Feed outage: nothing to do; the last stored data stays live. Rollback: `git revert <commit>`
(data and generated HTML are committed together).
