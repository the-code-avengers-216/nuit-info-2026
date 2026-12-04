# Team workflow – environments, branches, promotion

> Moved from the original starter README. The project itself is described in the [main README](../README.md).

## Environments

| Environment | Branch    | URL                                          | Who merges into it            |
|-------------|-----------|----------------------------------------------|-------------------------------|
| **prod**    | `main`    | `https://<org>.github.io/<repo>/`            | release PR from `preprod`     |
| **preprod** | `preprod` | `https://<org>.github.io/<repo>/preprod/`    | promotion PR from `dev`       |
| **dev**     | `dev`     | `https://<org>.github.io/<repo>/dev/`        | everyone's feature PRs        |
| **preview** | your PR   | `https://<org>.github.io/<repo>/pr/<number>/`| automatic, link posted on PR  |

All of them, with the commit each one runs: `https://<org>.github.io/<repo>/environments.html`.
Non-prod pages show a yellow banner with the environment name and commit.

```
feature/xyz ──PR──▶ dev ──PR──▶ preprod ──PR──▶ main
   (squash)        (merge commit)   (merge commit, 1 approval)
```

## How to work (everyone)

1. `git switch dev && git pull`
2. `git switch -c feature/short-name` (or `fix/…`, `defi/cgi-casino`, …)
3. Commit and push, then open a PR **into `dev`** (it's the default target).
4. Wait for the green checks and open the **preview link** the bot posts. Check it on a phone and with the keyboard.
5. Merge with **Squash and merge**. The branch is deleted automatically; `dev` redeploys in ~1 minute.

Rules enforced by GitHub: no direct push to `main`/`preprod`/`dev`, the site must build (`build` check), and the promotion order is respected (`flow-guard` check).

## Promoting (cloud engineer / whoever is on release duty)

```bash
scripts/promote.sh preprod        # dev → preprod   (test there, show it to the team)
scripts/promote.sh prod           # preprod → main  (needs 1 approval)
scripts/promote.sh prod --auto    # merges by itself once approved and green
```

Always merge promotions with **Create a merge commit**, never squash.

**Hotfix in production:** branch `hotfix/xyz` from `main`, PR into `main`, then open a PR `main → dev` so the fix isn't lost.

**Freeze for the end of the night:**

```bash
gh variable set PROD_FREEZE --body true    # PRs into main are now blocked
# a critical fix can still go in with the label "freeze-exception"
gh variable set PROD_FREEZE --body false   # unfreeze
```

## Plain HTML or a framework? Both work

- **No `package.json`** → the `site/` folder is published as is (DocAgent has a `package.json`, so this fallback is unused). Use **relative links** (`assets/app.js`, not `/assets/app.js`) so it works under `/preprod/`, `/dev/`, `/pr/N/`.
- **With `package.json`** → the pipeline runs `npm ci && npm run build` and publishes `dist/`.
  Different output folder? Set the repo variable: `gh variable set BUILD_DIR --body build`.
  `npm run lint` and `npm test` run in CI automatically if they exist.

The build receives the folder it will be served from in `BASE_PATH` (e.g. `/repo/dev/`). Tell your framework:

```js
// Vite – vite.config.js
export default { base: process.env.BASE_PATH ?? '/' }

// Next.js (static export) – next.config.js   (set BUILD_DIR=out)
module.exports = { output: 'export', basePath: (process.env.BASE_PATH ?? '/').replace(/\/$/, ''), trailingSlash: true }

// Angular – package.json "build": "ng build --base-href $BASE_PATH"   (set BUILD_DIR=dist/<app>/browser)
// Create React App uses PUBLIC_URL, which is already set.
```

Single-page apps with client-side routing: prefer hash routing (`#/page`) on GitHub Pages, deep links to `/dev/page` would 404.

`SITE_ENV` (and `VITE_SITE_ENV`) contains `prod`, `preprod`, `dev` or `pr-N` if you want to change behaviour per environment.

## Run locally

```bash
# plain HTML
npx serve site
# framework
npm install && npm run dev
```
