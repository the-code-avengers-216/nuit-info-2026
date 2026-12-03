#!/usr/bin/env bash
# Opens (or reuses) the promotion pull request between environments.
#
#   scripts/promote.sh preprod          # dev     → preprod
#   scripts/promote.sh prod             # preprod → main (production)
#   scripts/promote.sh prod --auto      # ...and merge automatically once CI is green
#
# Promotions are merged with a merge commit (never squash) so branches stay in sync.
set -euo pipefail

target="${1:-}"; auto="${2:-}"
case "$target" in
  preprod) head=dev;     base=preprod; title="Promote dev → preprod" ;;
  prod)    head=preprod; base=main;    title="Release preprod → prod" ;;
  *) echo "Usage: $0 preprod|prod [--auto]"; exit 1 ;;
esac

existing="$(gh pr list --base "$base" --head "$head" --state open --json url --jq '.[0].url')"
if [ -n "$existing" ]; then
  url="$existing"
  echo "A promotion PR is already open: $url"
else
  changes="$(git fetch -q origin "$base" "$head" && git log --oneline --no-merges "origin/$base..origin/$head" | head -30)"
  if [ -z "$changes" ]; then echo "Nothing to promote: $base already contains $head."; exit 0; fi
  url="$(gh pr create --base "$base" --head "$head" --title "$title" \
          --body "$(printf 'Changes included:\n\n```\n%s\n```\n\nMerge with **Create a merge commit** (not squash).' "$changes")")"
  echo "Opened: $url"
fi

if [ "$auto" = "--auto" ]; then
  gh pr merge "$url" --merge --auto && echo "Will merge automatically when checks pass."
fi
