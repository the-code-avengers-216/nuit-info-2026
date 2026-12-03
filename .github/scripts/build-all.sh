#!/usr/bin/env bash
# Assembles the WHOLE GitHub Pages site from every environment, in one go:
#
#   main     -> /            (prod)
#   preprod  -> /preprod/    (test / jury rehearsal)
#   dev      -> /dev/        (integration)
#   PR #N    -> /pr/N/       (preview of each open pull request)
#
# GitHub Pages serves one site per repository, so every deploy rebuilds all of them
# from the current tip of each branch. That way no deploy can overwrite another one,
# and a closed PR's preview disappears on the next deploy.
#
# Usage: build-all.sh [output_dir]       (default: _site)
# Env:   GITHUB_REPOSITORY (owner/repo)  used to compute the public base path
#        SITE_ROOT                       override the base path (e.g. "/" for local tests)
#        GH_TOKEN                        enables PR previews (needs `gh`)
#        MAX_PREVIEWS                    cap on PR previews (default 15)
#        BUILD_DIR / STATIC_DIR          passed to build-one.sh
set -euo pipefail

OUT="${1:-_site}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(git rev-parse --show-toplevel)"
work="$(mktemp -d)"
trap 'rm -rf "$work"; git -C "$repo_root" worktree prune >/dev/null 2>&1 || true' EXIT

rm -rf "$OUT"; mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"

# ---- public base path --------------------------------------------------------
if [ -n "${SITE_ROOT:-}" ]; then
  root="$SITE_ROOT"
else
  owner="$(echo "${GITHUB_REPOSITORY%%/*}" | tr '[:upper:]' '[:lower:]')"
  repo="${GITHUB_REPOSITORY#*/}"
  if [ "$(echo "$repo" | tr '[:upper:]' '[:lower:]')" = "${owner}.github.io" ]; then
    root="/"
  else
    root="/${repo}/"
  fi
fi
origin_url=""
if [ -n "${GITHUB_REPOSITORY:-}" ]; then
  origin_url="https://$(echo "${GITHUB_REPOSITORY%%/*}" | tr '[:upper:]' '[:lower:]').github.io"
fi

# ---- fetch every ref we may need ----------------------------------------------
if git remote get-url origin >/dev/null 2>&1; then
  for b in main preprod dev; do
    git fetch --quiet --no-tags origin "+refs/heads/$b:refs/remotes/origin/$b" 2>/dev/null \
      || echo "ℹ branch '$b' not found on origin (skipped)"
  done
fi

resolve() {  # first ref that exists -> commit sha
  local r
  for r in "$@"; do
    if git rev-parse --verify -q "$r^{commit}" >/dev/null; then git rev-parse "$r^{commit}"; return 0; fi
  done
  return 1
}

declare -a rows=()   # for the environments page: "label|path|sha|status"

failed_page() {  # keeps the site usable when a non-prod build breaks
  local dir="$1" label="$2" sha="$3"
  mkdir -p "$dir"
  cat > "$dir/index.html" <<HTML
<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Build failed – ${label}</title>
<body style="font-family:system-ui,sans-serif;max-width:40rem;margin:4rem auto;padding:0 1rem;line-height:1.5">
<h1>Build failed for ${label}</h1>
<p>Commit <code>${sha}</code> did not build. Open the repository's <strong>Actions</strong> tab to see the log.</p>
</body></html>
HTML
}

build_env() {  # label  sub_path  env_name  sha  [fatal]
  local label="$1" sub="$2" env_name="$3" sha="$4" fatal="${5:-false}"
  local wt="$work/$env_name" dest="$OUT/$sub"
  git worktree add --quiet --detach "$wt" "$sha"
  if "$here/build-one.sh" "$wt" "$dest" "${root}${sub}" "$env_name" "$sha"; then
    rows+=("$label|${root}${sub}|${sha:0:7}|ok")
  else
    if [ "$fatal" = "true" ]; then
      echo "::error::Production build failed – aborting deploy so the last good site stays online."
      exit 1
    fi
    echo "::warning::$label build failed – publishing an error page for it instead."
    rm -rf "$dest"; failed_page "$dest" "$label" "$sha"
    rows+=("$label|${root}${sub}|${sha:0:7}|failed")
  fi
  git worktree remove --force "$wt" >/dev/null 2>&1 || true
}

# ---- 1. prod (root of the site) – must exist and must build -------------------
if sha="$(resolve refs/remotes/origin/main refs/heads/main)"; then
  build_env "prod (main)" "" "prod" "$sha" true
else
  echo "::error::No 'main' branch found."; exit 1
fi

# ---- 2. preprod and dev -------------------------------------------------------
for pair in "preprod:preprod" "dev:dev"; do
  b="${pair%%:*}"
  if sha="$(resolve "refs/remotes/origin/$b" "refs/heads/$b")"; then
    rm -rf "${OUT:?}/$b"
    build_env "$b" "$b/" "$b" "$sha"
  fi
done

# ---- 3. previews of open pull requests ----------------------------------------
if [ -n "${GH_TOKEN:-}" ] && command -v gh >/dev/null && [ -n "${GITHUB_REPOSITORY:-}" ]; then
  max="${MAX_PREVIEWS:-15}"
  prs="$(gh pr list -R "$GITHUB_REPOSITORY" --state open --limit "$max" \
          --json number,isCrossRepository --jq '.[] | select(.isCrossRepository|not) | .number')" \
    || { echo "::warning::Could not list pull requests – previews skipped this time."; prs=""; }
  rm -rf "${OUT:?}/pr"
  for n in $prs; do
    if git fetch --quiet --no-tags origin "+refs/pull/$n/head:refs/remotes/pr/$n"; then
      build_env "PR #$n" "pr/$n/" "pr-$n" "$(git rev-parse "refs/remotes/pr/$n")"
    fi
  done
else
  echo "ℹ PR previews skipped (needs GH_TOKEN, gh and GITHUB_REPOSITORY)."
fi

# ---- 4. housekeeping: robots, jekyll off, environments page -------------------
touch "$OUT/.nojekyll"
{
  [ -f "$OUT/robots.txt" ] && cat "$OUT/robots.txt" && echo
  [ -f "$OUT/robots.txt" ] || echo "User-agent: *"
  echo "Disallow: ${root}preprod/"
  echo "Disallow: ${root}dev/"
  echo "Disallow: ${root}pr/"
} > "$work/robots.txt" && mv "$work/robots.txt" "$OUT/robots.txt"

{
  cat <<'HTML'
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Environments</title>
<style>
 body{font-family:system-ui,sans-serif;max-width:46rem;margin:3rem auto;padding:0 1rem;line-height:1.5;color:#1d1d1f;background:#fff}
 table{border-collapse:collapse;width:100%} th,td{text-align:left;padding:.5rem;border-bottom:1px solid #ddd}
 .ok{color:#0a6b2d}.failed{color:#b3261e} code{font-size:.95em}
 @media (prefers-color-scheme:dark){body{background:#151517;color:#eee}th,td{border-color:#333}.ok{color:#5fd38a}.failed{color:#ff8a80}}
</style></head><body>
<h1>Environments</h1>
<table><thead><tr><th scope="col">Environment</th><th scope="col">Commit</th><th scope="col">Status</th></tr></thead><tbody>
HTML
  for r in "${rows[@]}"; do
    IFS='|' read -r label path sha status <<<"$r"
    echo "<tr><td><a href=\"${path}\">${label}</a></td><td><code>${sha}</code></td><td class=\"${status}\">${status}</td></tr>"
  done
  echo "</tbody></table><p>Generated $(date -u '+%Y-%m-%d %H:%M UTC').</p></body></html>"
} > "$OUT/environments.html"

# ---- 5. summary ----------------------------------------------------------------
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"
{
  echo "### Deployed environments"
  echo "| Environment | URL | Commit | Status |"
  echo "|---|---|---|---|"
  for r in "${rows[@]}"; do
    IFS='|' read -r label path sha status <<<"$r"
    echo "| $label | ${origin_url}${path} | \`$sha\` | $status |"
  done
  echo
  echo "All environments: ${origin_url}${root}environments.html"
} | tee -a "$summary"
