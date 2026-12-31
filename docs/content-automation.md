# Content refresh: unattended publishing and recovery

`.github/workflows/content-refresh.yml` runs daily (21:17 UTC; GitHub often starts it a few hours late).

1. Unit tests.
2. `scripts/publish_content.sh`: fetch, validate, render, then `scripts/content_guard.py`.
   Only the five generated files are committed and pushed to `main` (no force push;
   a rejected push is rebuilt on the latest `main`, up to 3 times).
3. Cloudflare deploys `main`. `scripts/verify_deploy.py` waits up to about 10 minutes (longer if the site is slow).
4. Feed problems fail the run after whatever could be fetched has been published.

## When a failure mail arrives

| Message | Meaning | Action |
|---|---|---|
| `blog feed … unavailable` / `YouTube feed unavailable` | Source down; stored data kept | None for a one-off. Check the source if it repeats |
| `possible missed items` | The feed shares nothing with stored data | Compare with the source and add missing items |
| `GUARD …`, `guard: BLOCKED` | Publishing would delete or degrade content; nothing pushed | Read the reason; fix data or code |
| `Unexpected changes` | A file outside the five changed; nothing pushed | Fix the script |
| `chinoba.org does not match main` | Deployment failed or is slow | Check the Cloudflare build; re-run the workflow |

Failed scheduled runs are mailed by GitHub to the user who last changed the schedule,
if Actions notifications are enabled for that account.

## Roll back

1. Stop publishing: `gh workflow disable content-refresh.yml`
2. `git pull`, find the bad commit (`git log -5 -- data index.html updates`), `git revert <sha>`, `git push`
3. Confirm: `python3 scripts/verify_deploy.py`
4. A feed still lists the item, so the next run would add it again. To keep it off the site, keep the
   item in `data/latest-*.json` with `"status": "draft"` (kept across refreshes).
5. Resume: `gh workflow enable content-refresh.yml`

## Before working locally

The workflow commits to `main` daily: run `git pull` first.

## Limits

- The blog feed lists 10 posts, the YouTube feed 15 videos. A stop of about a week or more can lose items.
- Each data file keeps 400 items. Beyond that the guard blocks publishing, so raise `MAX_STORED` before then.
- Changing a post's URL after publication adds a second entry.

## Follow-ups (recorded 2026-12-31, not started)

- Backfill the videos announced by the 4-7 December 2026 posts (published before the first import).
- Some `i0.wp.com` image URLs in the blog data return 404 (originals respond; not shown on the pages).
- Move `actions/checkout` and `actions/setup-python` off the deprecated Node.js 20 runtime.
- Raise the 400-item cap (`MAX_STORED`) before the video data reaches it, in about a year.
