#!/usr/bin/env bash
# Fails if a built HTML page links to a local file that does not exist
# (catches broken relative paths before they reach the jury).
# External links, absolute paths, anchors, mailto:, data: etc. are ignored.
#
#   check-links.sh <built_site_dir>
set -uo pipefail
site="${1:?built site dir}"
broken=0

while IFS= read -r -d '' page; do
  dir="$(dirname "$page")"
  while IFS= read -r link; do
    link="${link%%#*}"; link="${link%%\?*}"
    case "$link" in
      ""|/*|*:*|*'{{'*|*'${'*) continue ;;
    esac
    target="$dir/$link"
    [ -d "$target" ] && target="$target/index.html"
    if [ ! -e "$target" ]; then
      echo "::error file=${page}::broken link: ${link}"
      broken=1
    fi
  done < <(grep -oE '(href|src)="[^"]*"' "$page" | sed -E 's/^(href|src)="//; s/"$//')
done < <(find "$site" -name '*.html' -print0)

[ "$broken" -eq 0 ] && echo "✔ no broken local links"
exit "$broken"
