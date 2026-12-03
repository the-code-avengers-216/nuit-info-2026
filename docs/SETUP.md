# Setup guide (cloud engineer, before Thursday 16:39)

Allow ~20 minutes. Everything after step 2 is automated by `scripts/setup-github.sh`.

## 1. Collect usernames

Ask every teammate for their **GitHub username** (they create an account if needed). Ask one trusted teammate to be **backup owner**, in case you fall asleep at 5am.

## 2. Create the organization (web only, GitHub has no API for this)

1. Go to <https://github.com/organizations/plan> → **Free** plan.
2. Name it `the-code-avengers-216` (GitHub org names allow only letters, numbers and hyphens, so no spaces or `_`), contact email = yours, "My personal account".
3. Skip the "invite members" screen: the script does it.

Keep the repository **public**: on the Free plan, GitHub Pages and branch protection only work for public repositories. (Juries will need to see the code anyway; if you really want it private until the deadline, a GitHub Team/Education plan is required.)

## 3. Install the tools

- Git and GitHub CLI: <https://cli.github.com> (`brew install gh`, `winget install GitHub.cli`, `sudo apt install gh`).
- `gh auth login` (GitHub.com → HTTPS → login with browser).
- Windows: run the scripts from **Git Bash**.

## 4. Run the setup

From this folder:

```bash
bash scripts/setup-github.sh \
  --org the-code-avengers-216 \
  --repo nuit-info-2026 \
  --members "alice,bob,carol,dave" \
  --admins "alice"
```

It may open the browser once to grant the `admin:org` permission (needed to create the team and invite people). It's safe to run it again if something fails halfway.

Tip: name the repo `<org>.github.io` if you want the prod URL without a sub-folder (`https://<org>.github.io/`).

## 5. Check it worked (5 minutes)

- [ ] **Actions** tab: the *Deploy* run is green.
- [ ] Prod, `/preprod/` and `/dev/` URLs open; preprod and dev show the yellow banner.
- [ ] `environments.html` lists the three environments with their commit.
- [ ] **Settings → Rules → Rulesets**: three active rulesets.
- [ ] Teammates accepted the invitation (**People** tab of the org).

## 6. Dry run with the team (do this, it catches 90% of problems)

Ask each teammate to make one tiny change end to end:

1. clone the repo, create `feature/hello-<name>`, add their name to `site/index.html`, open a PR into `dev`;
2. check the preview link the bot posts, squash-merge;
3. you then run `scripts/promote.sh preprod`, merge, then `scripts/promote.sh prod`, approve, merge.

If someone can't push, they probably haven't accepted the org invitation yet.

## 7. On the night

- **16:39** – subject out. Once the stack is chosen, if it's a framework: add `package.json`, set `BUILD_DIR` if not `dist`, configure the base path (see README).
- **Every 1–2 h** – `promote.sh preprod`, check, `promote.sh prod`. Never let prod be empty or stale.
- **~07:00** – last feature freeze: `gh variable set PROD_FREEZE --body true`.
- **Before submission** – open the prod URL in a private window and on a phone; that's the link you submit, with the repo link.

## What was configured (for your pitch / README)

| Item | Setting |
|------|---------|
| Branches | `main` = prod, `preprod` = test, `dev` = integration (default branch) |
| Protection | PR required everywhere, `build` + `flow-guard` checks required, no force-push/deletion, 1 approval on `main`, org owners can bypass |
| Merge strategy | squash into `dev`, merge commits for promotions; merged branches auto-deleted |
| Pipelines | `CI` (build, lint/test if present, broken-link check), `Flow guard` (promotion order + freeze), `Deploy` (all environments + PR previews to GitHub Pages) |
| Security | Actions token read-only by default, deploy runs scripts from the default branch, no previews for fork PRs, non-prod environments excluded from search engines |
