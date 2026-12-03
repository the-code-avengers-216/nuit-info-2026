#!/usr/bin/env bash
# Builds ONE version of the site.
#
#   build-one.sh <source_dir> <output_dir> <base_path> <env_name> [git_sha]
#
#   source_dir  checkout of the code to build
#   output_dir  where the built site is copied
#   base_path   public URL path the site will be served from, e.g. /my-repo/dev/
#   env_name    prod | preprod | dev | pr-12 | ci
#
# Two modes, picked automatically:
#   * package.json present -> npm install + "npm run build", output = $BUILD_DIR (default: dist)
#   * otherwise            -> plain static site, the $STATIC_DIR folder is published (default: site)
#
# The build receives BASE_PATH / PUBLIC_URL / SITE_ENV (and VITE_* copies) as environment
# variables so frameworks can load assets from the right sub-folder.
set -euo pipefail

src="${1:?source dir}"
out="${2:?output dir}"
base="${3:?base path}"
env_name="${4:?env name}"
sha="${5:-$(git -C "$src" rev-parse HEAD 2>/dev/null || echo unknown)}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"   # absolute, because we cd into the source below

BUILD_DIR="${BUILD_DIR:-dist}"
STATIC_DIR="${STATIC_DIR:-site}"

export BASE_PATH="$base" PUBLIC_URL="$base" SITE_ENV="$env_name"
export VITE_BASE_PATH="$base" VITE_SITE_ENV="$env_name" NEXT_PUBLIC_SITE_ENV="$env_name"

cd "$src"
if [ -f package.json ]; then
  echo "▶ [$env_name] npm build (output folder: $BUILD_DIR, base: $base)"
  if [ -f package-lock.json ]; then
    npm ci --no-audit --no-fund
  else
    npm install --no-audit --no-fund
  fi
  npm run build
  # Optional quality gates: run only if the scripts exist in package.json.
  if [ "${RUN_CHECKS:-false}" = "true" ]; then
    npm run --if-present lint
    npm test --if-present
  fi
  built="$BUILD_DIR"
else
  echo "▶ [$env_name] static site (folder: $STATIC_DIR, base: $base)"
  built="$STATIC_DIR"
fi

if [ ! -f "$built/index.html" ]; then
  echo "::error::No index.html in '$built'. Set the BUILD_DIR (npm) or STATIC_DIR (static) repository variable to your output folder."
  exit 1
fi

mkdir -p "$out"
cp -R "$built"/. "$out"/

# Small metadata file: lets the page show which environment / commit it is.
built_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
printf '{"env":"%s","sha":"%s","builtAt":"%s","basePath":"%s"}\n' \
  "$env_name" "$sha" "$built_at" "$base" > "$out/site-env.json"

echo "✔ [$env_name] built $(find "$out" -type f | wc -l | tr -d ' ') files"
