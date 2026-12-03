#!/usr/bin/env bash
# One-shot setup of the team repository on GitHub (safe to re-run).
#
#   scripts/setup-github.sh --org my-org --repo nuit-info-2026 \
#       --members "alice,bob,carol" [--admins "alice"] [--team code-avengers-216]
#
# What it does:
#   1. creates the PUBLIC repo in your organization (GitHub Pages is free only for public repos)
#   2. sets repo options (auto-delete merged branches, auto-merge, read-only Actions token)
#   3. turns on GitHub Pages with "GitHub Actions" as source
#   4. pushes this starter and creates the branches main (prod), preprod, dev
#   5. makes dev the default branch (new PRs target dev)
#   6. protects main / preprod / dev with rulesets (PR + CI required, no force-push/delete)
#   7. creates a team with write access and invites your teammates to it
#   8. triggers the first deployment and prints the URLs
#
# Requirements: git, GitHub CLI (`gh`) logged in as an OWNER of the organization.
set -euo pipefail

ORG="" REPO="" MEMBERS="" ADMINS="" TEAM="code-avengers-216"
while [ $# -gt 0 ]; do
  case "$1" in
    --org) ORG="$2"; shift 2 ;;
    --repo) REPO="$2"; shift 2 ;;
    --members) MEMBERS="$2"; shift 2 ;;
    --admins) ADMINS="$2"; shift 2 ;;
    --team) TEAM="$2"; shift 2 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done
[ -n "$ORG" ]  || read -rp "GitHub organization: " ORG
[ -n "$REPO" ] || read -rp "Repository name (e.g. nuit-info-2026): " REPO
[ -n "$MEMBERS" ] || read -rp "Teammates' GitHub usernames, comma-separated (empty = skip): " MEMBERS

R="$ORG/$REPO"
step() { printf '\n\033[1;34m▶ %s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✔\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '\n\033[31m✖ %s\033[0m\n' "$*"; exit 1; }

cd "$(dirname "$0")/.."

# ---- 0. checks ------------------------------------------------------------------
step "Checking tools and permissions"
command -v git >/dev/null || die "git is not installed."
command -v gh  >/dev/null || die "GitHub CLI is not installed: https://cli.github.com"
gh auth status >/dev/null 2>&1 || die "Run 'gh auth login' first."

scopes="$(gh api -i user 2>/dev/null | tr -d '\r' | grep -i '^x-oauth-scopes:' || true)"
if [ -n "$scopes" ] && { ! grep -q 'admin:org' <<<"$scopes" || ! grep -q 'workflow' <<<"$scopes"; }; then
  warn "Your gh token needs the admin:org and workflow scopes – opening the browser to add them."
  gh auth refresh -h github.com -s admin:org,workflow
fi
ME="$(gh api user --jq .login)"
role="$(gh api "orgs/$ORG/memberships/$ME" --jq .role 2>/dev/null || true)"
[ "$role" = "admin" ] || die "You ($ME) must be an owner of the organization '$ORG'. Create it first: https://github.com/organizations/plan (Free plan)."
gh auth setup-git >/dev/null 2>&1 || true
ok "logged in as $ME, owner of $ORG"

# ---- 1. repository ----------------------------------------------------------------
step "Repository $R"
if gh repo view "$R" >/dev/null 2>&1; then
  ok "already exists"
else
  gh repo create "$R" --public --description "The Code Avengers_216 – Nuit de l'Info 2026" >/dev/null
  ok "created (public)"
fi

# ---- 2. repository options ----------------------------------------------------------
step "Repository options"
gh api -X PATCH "repos/$R" --silent \
  -F delete_branch_on_merge=true -F allow_auto_merge=true \
  -F allow_merge_commit=true -F allow_squash_merge=true -F allow_rebase_merge=false \
  -F has_wiki=false -F has_issues=true \
  -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=PR_BODY
gh api -X PUT "repos/$R/actions/permissions/workflow" --silent \
  -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false
ok "merged branches auto-deleted, auto-merge on, Actions token read-only by default"

# ---- 3. GitHub Pages ----------------------------------------------------------------
step "GitHub Pages"
enable_pages() {
  if gh api "repos/$R/pages" >/dev/null 2>&1; then
    gh api -X PUT "repos/$R/pages" -f build_type=workflow --silent || return 1
  else
    gh api -X POST "repos/$R/pages" -f build_type=workflow --silent || return 1
  fi
  # Let every branch / PR deploy (the deploy workflow itself decides what to publish).
  echo '{"deployment_branch_policy": null}' \
    | gh api -X PUT "repos/$R/environments/github-pages" --input - --silent || return 1
}
pages_later=false
if enable_pages 2>/dev/null; then ok "source = GitHub Actions"; else pages_later=true; warn "will retry after the first push"; fi

# ---- 4. code and branches ---------------------------------------------------------
step "Pushing the starter and creating branches"
[ -d .git ] || git init -q -b main
# Identity for THIS repository only (stored in .git/config). Your global Git
# config, used by your other projects (e.g. GitLab at work), is not touched.
if [ -z "$(git config --local user.email || true)" ]; then
  gh_name="$(gh api user --jq '.name // ""' 2>/dev/null || true)"
  git config --local user.name "${gh_name:-$ME}"
  git config --local user.email "$(gh api user --jq .id)+$ME@users.noreply.github.com"
fi
ok "commits in this repo signed as: $(git config --local user.name) <$(git config --local user.email)>"
if ! git rev-parse --verify -q HEAD >/dev/null; then
  git add -A
  git commit -q -m "chore: project starter (pipelines, environments, placeholder site)"
fi
remote_url="https://github.com/$R.git"
if git remote get-url origin >/dev/null 2>&1; then
  git remote set-url origin "$remote_url"
else
  git remote add origin "$remote_url"
fi
current="$(git branch --show-current)"
[ "$current" = "main" ] || git branch -M "$current" main
if git ls-remote --exit-code --heads origin main >/dev/null 2>&1; then
  ok "main already on GitHub (not pushed again)"
else
  git push -q -u origin main
  ok "main pushed"
fi
for b in preprod dev; do
  if git ls-remote --exit-code --heads origin "$b" >/dev/null 2>&1; then
    ok "$b already exists"
  else
    git push -q origin "main:refs/heads/$b"
    ok "$b created from main"
  fi
done

if [ "$pages_later" = "true" ]; then
  enable_pages && ok "GitHub Pages enabled (source = GitHub Actions)" \
    || die "Could not enable GitHub Pages. Do it by hand: repo Settings → Pages → Source: GitHub Actions, then re-run this script."
fi

# ---- 5. default branch ------------------------------------------------------------
gh api -X PATCH "repos/$R" -f default_branch=dev --silent
ok "default branch = dev"

# ---- 6. branch protection (rulesets) ----------------------------------------------
step "Protecting main, preprod and dev"
ruleset_json() {  # name branch approvals merge_methods_json_or_empty
  local methods=""
  [ -n "$4" ] && methods=", \"allowed_merge_methods\": $4"
  cat <<JSON
{
  "name": "$1",
  "target": "branch",
  "enforcement": "active",
  "bypass_actors": [ { "actor_id": 1, "actor_type": "OrganizationAdmin", "bypass_mode": "always" } ],
  "conditions": { "ref_name": { "include": ["refs/heads/$2"], "exclude": [] } },
  "rules": [
    { "type": "deletion" },
    { "type": "non_fast_forward" },
    { "type": "pull_request", "parameters": {
        "required_approving_review_count": $3,
        "dismiss_stale_reviews_on_push": false,
        "require_code_owner_review": false,
        "require_last_push_approval": false,
        "required_review_thread_resolution": false$methods } },
    { "type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": false,
        "required_status_checks": [ { "context": "build" }, { "context": "flow-guard" } ] } }
  ]
}
JSON
}
upsert_ruleset() {  # name branch approvals merge_methods
  local id
  id="$(gh api "repos/$R/rulesets" --jq ".[] | select(.name==\"$1\") | .id" 2>/dev/null | head -1)"
  local method=POST path="repos/$R/rulesets"
  [ -n "$id" ] && { method=PUT; path="repos/$R/rulesets/$id"; }
  if ruleset_json "$1" "$2" "$3" "$4" | gh api -X "$method" "$path" --input - --silent 2>/dev/null; then
    ok "$2: PR required, $3 approval(s), CI must pass, no force-push or deletion"
  elif ruleset_json "$1" "$2" "$3" "" | gh api -X "$method" "$path" --input - --silent; then
    ok "$2: PR required, $3 approval(s), CI must pass (merge-method restriction not supported, skipped)"
  else
    die "Could not create the ruleset for $2."
  fi
}
# Promotions (dev→preprod→main) use real merge commits so the branches never diverge.
upsert_ruleset "prod (main)"     main    1 '["merge"]'
upsert_ruleset "preprod"         preprod 0 '["merge"]'
upsert_ruleset "dev"             dev     0 '["squash","merge"]'
warn "Org owners (you) can bypass these rules in an emergency."

# ---- 7. labels ------------------------------------------------------------------------
step "Labels"
gh label create "freeze-exception" -R "$R" --force --color B60205 --description "Allowed into main during the production freeze" >/dev/null
gh label create "subject"          -R "$R" --force --color 0E8A16 --description "National subject" >/dev/null
gh label create "défi"             -R "$R" --force --color 5319E7 --description "Sponsor challenge" >/dev/null
gh label create "a11y"             -R "$R" --force --color 1D76DB --description "Accessibility" >/dev/null
gh label create "infra"            -R "$R" --force --color 6E5494 --description "CI/CD, hosting" >/dev/null
ok "freeze-exception, subject, défi, a11y, infra"

# ---- 8. team and invitations ------------------------------------------------------------
step "Team '$TEAM' and invitations"
slug="$(gh api "orgs/$ORG/teams" --paginate --jq ".[] | select(.name==\"$TEAM\") | .slug" | head -1)"
if [ -z "$slug" ]; then
  slug="$(gh api -X POST "orgs/$ORG/teams" -f name="$TEAM" -f privacy=closed --jq .slug)"
  ok "team created"
fi
gh api -X PUT "orgs/$ORG/teams/$slug/repos/$R" -f permission=push --silent
ok "team has write access to $REPO"

IFS=',' read -ra people <<<"$MEMBERS"
for p in "${people[@]}"; do
  p="$(echo "$p" | tr -d ' @')"; [ -z "$p" ] && continue
  [ "$p" = "$ME" ] && continue
  if ! gh api "users/$p" --silent 2>/dev/null; then warn "$p: no such GitHub user (check spelling)"; continue; fi
  state="$(gh api -X PUT "orgs/$ORG/teams/$slug/memberships/$p" -f role=member --jq .state 2>/dev/null || echo error)"
  case "$state" in
    active)  ok "$p is in the team" ;;
    pending) ok "$p invited (must accept the email or https://github.com/orgs/$ORG/invitation)" ;;
    *)       warn "$p: could not be invited" ;;
  esac
done
IFS=',' read -ra owners <<<"$ADMINS"
for a in "${owners[@]}"; do
  a="$(echo "$a" | tr -d ' @')"; [ -z "$a" ] || [ "$a" = "$ME" ] && continue
  state="$(gh api -X PUT "orgs/$ORG/memberships/$a" -f role=admin --jq .state 2>/dev/null || echo error)"
  [ "$state" = "error" ] && warn "$a: could not be made owner" || ok "$a will be a backup owner ($state)"
done

# ---- 9. first deployment ---------------------------------------------------------------
step "First deployment"
sleep 3
gh workflow run deploy.yml -R "$R" --ref dev >/dev/null 2>&1 \
  && ok "deploy started: https://github.com/$R/actions" \
  || warn "could not start it automatically – run it from the Actions tab (Deploy → Run workflow)"

owner_lc="$(echo "$ORG" | tr '[:upper:]' '[:lower:]')"
if [ "$(echo "$REPO" | tr '[:upper:]' '[:lower:]')" = "$owner_lc.github.io" ]; then base="https://$owner_lc.github.io/"; else base="https://$owner_lc.github.io/$REPO/"; fi
cat <<EOF

$(printf '\033[1;32m')Done.$(printf '\033[0m') In 1–2 minutes your sites will be live:

  prod      $base
  preprod   ${base}preprod/
  dev       ${base}dev/
  previews  ${base}pr/<PR number>/
  overview  ${base}environments.html

  repo      https://github.com/$R
EOF
