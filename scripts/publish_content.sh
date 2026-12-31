#!/usr/bin/env bash
# Refresh content and push it to main, only when every check passes. Never force-pushes.
# DRY_RUN=true runs the pipeline and the checks without committing.
set -euo pipefail

REPORT="${REPORT:?set REPORT to a file outside the repository}"
DRY_RUN="${DRY_RUN:-false}"
PIPELINE="${PIPELINE:-python3 scripts/update_content.py all --report}"
FILES=(data/latest-blog.json data/latest-videos.json data/whats-new-state.json index.html updates/index.html)
ALLOWED='^(data/latest-blog\.json|data/latest-videos\.json|data/whats-new-state\.json|index\.html|updates/index\.html)$'

if [ -n "$(git status --porcelain --untracked-files=all)" ]; then
  echo "Working tree is not clean; refusing to run."; exit 1
fi
if [ "$DRY_RUN" != true ]; then
  git fetch --quiet origin main
  if [ "$(git rev-parse HEAD)" != "$(git rev-parse FETCH_HEAD)" ]; then
    # a commit landed after checkout (or this is a developer machine with local commits)
    if git merge-base --is-ancestor HEAD FETCH_HEAD; then git reset --quiet --hard FETCH_HEAD
    else echo "HEAD is not part of origin/main; refusing to run."; exit 1; fi
  fi
fi

for attempt in 1 2 3; do
  : > "$REPORT"
  $PIPELINE "$REPORT"

  changed="$(git status --porcelain --untracked-files=all | cut -c4-)"
  bad="$(printf '%s\n' "$changed" | grep -Ev "$ALLOWED" | grep -v '^$' || true)"
  if [ -n "$bad" ]; then echo "Unexpected changes, nothing pushed:"; echo "$bad"; exit 1; fi
  python3 scripts/content_guard.py

  if [ -z "$changed" ]; then echo "No changes."; exit 0; fi
  if [ "$DRY_RUN" = true ]; then echo "Dry run, would commit:"; git diff --stat; exit 0; fi

  git add -- "${FILES[@]}"
  git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit --quiet -m "chore: refresh blog and YouTube content"
  if git push origin HEAD:main; then echo "Published $(git rev-parse HEAD)"; exit 0; fi

  echo "Push rejected (attempt $attempt); rebuilding on the latest main."
  git fetch --quiet origin main
  git reset --quiet --hard FETCH_HEAD
done
echo "Could not push after 3 attempts."; exit 1
