---
title: "Deploy to Cloudflare Pages"
description: "Deploy to Cloudflare Pages — beamng.cad documentation."
sidebar:
  order: 4
---

The site builds to static files in `website/dist/`. It needs no server adapter, database or Pages Functions. The production hostname is `beamng-cad.mcneds.dev`, with Pages project `beamng-cad-docs` and source repository [mcneds/BeamNG.cad](https://github.com/mcneds/BeamNG.cad).

## Build and preview

From `website/`:

```powershell
npm ci
npm run check
npm run build
npm run preview
```

Confirm the landing page, a guide and search work in the production preview. The build checks internal links and publication boundaries.

## Preview a pull request

The **Verify → handbook** job builds the complete site from its checked-out
revision, exercises standalone navigation and mathematics in Chromium at desktop
and phone widths, and retains `dist/` for review. The artifact name includes the
PR number and full actual checkout SHA. It remains downloadable when a browser
check fails after a successful build; inspect that run's check result before
treating it as verified.

GitHub normally checks out a generated PR merge commit. `/preview-build/` shows
that actual commit separately from the PR head and base, along with the build
time and CI run. `/preview-build.json` records the same identity and each output
file's SHA-256. The JSON manifest itself is excluded from that inventory.

Download and extract the artifact, preserving all files and directories, then:

```powershell
python -m http.server 4321 --bind 127.0.0.1 --directory '<extracted directory>'
```

Open `http://127.0.0.1:4321/` and `http://127.0.0.1:4321/preview-build/`.
Fonts, styles, browser scripts, selected data and search remain part of the site;
copying only rendered HTML loses those dependencies. Distribution contains only
`dist/`, not the source repository, `.env`, CAD, recordings or agent sessions.

### Build the exact PR head

Use an isolated, clean worktree at the PR head with the full repository present.
The builder checks implementation inputs and refuses uncommitted or missing
tracked files. After `npm ci`, substitute the full PR head and base SHAs:

```powershell
npm run preview:build -- --pr=107 --head=FULL_PR_HEAD_SHA --base=FULL_PR_BASE_SHA --archive=../artifacts/preview-107.tar.gz
npm test -- tests/site.spec.ts tests/math-handbook.spec.ts
```

This runs `npm run check` and `npm run build`, checks that the checkout stayed
unchanged, then records and validates the complete output. It does not switch
branches or change the required CI checkout. Only CI passes
`--allow-merge-checkout`; that option accepts a merge only when its two parents
match the recorded PR head and base.

Choose a fresh archive path. The builder refuses to replace an existing archive.
Extract with `tar -xzf <archive> -C <empty directory>` and serve that directory
using the HTTP command above. The archive needs `tar`; the CI download already
contains a ZIP of the complete static output.

### Upload a preview to the existing project

Provide `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` through the deployment
environment for the existing `beamng-cad-docs` project. The token must permit
reading that project and uploading a Pages deployment. Do not put credentials in
source or the preview artifact. The preview command uses these environment
credentials; an interactive Wrangler login alone does not supply its project
preflight.

Use the **actual checkout SHA** in both arguments, including for a CI merge
artifact. For PR 107:

```powershell
npm run deploy:preview -- --commit=FULL_CHECKOUT_SHA --branch=pr-107-FULL_CHECKOUT_SHA --dry-run
npm run deploy:preview -- --commit=FULL_CHECKOUT_SHA --branch=pr-107-FULL_CHECKOUT_SHA
```

For an extracted artifact, add `--dist='<extracted directory>'`. The dry run
verifies the local artifact without contacting Cloudflare. The upload verifies
every file again, reads the existing project's settings and requires its
production branch to remain `main`. It refuses another project, a production
branch, a shortened SHA, a mismatched commit or a changed artifact. Wrangler
receives the explicit preview branch and full commit, runs noninteractively, and
can access only a temporary copy of the validated static output. No project or
custom domain is created.

The PR verification workflow has read-only repository permissions and no
Cloudflare credentials. Upload is a separate authorized operation using the
reviewed tooling and artifact. See Cloudflare's [Direct Upload with continuous
integration](https://developers.cloudflare.com/pages/how-to/use-direct-upload-with-continuous-integration/)
and [project API](https://developers.cloudflare.com/api/resources/pages/subresources/projects/methods/get/).

## Production deployment

Keep the existing Pages project and hosting configuration. Its Git integration
builds `main` using the settings below. For an intentional manual production
deployment from the approved production checkout:

```powershell
npx wrangler login
$env:SITE_URL = 'https://beamng-cad.mcneds.dev'
$env:CLOUDFLARE_PAGES_PROJECT = 'beamng-cad-docs'
npm run deploy
```

Alternatively copy `.env.example` to `.env` and set those values. The production
script runs the canonical npm check/build commands, including calculation,
evidence, link and publication checks, before uploading `dist/`. Use
`deploy:preview` for PR review builds.

`SITE_URL` must be an HTTPS origin with no path, query or fragment. It supplies
canonical metadata and the sitemap. Local previews can omit it. The PR builder
uses only an explicitly exported `SITE_URL`, so a local `.env` cannot silently
give a review build the production origin.

## Attach the custom domain

In Cloudflare, open **Workers & Pages → your Pages project → Custom domains** and add the hostname. Follow that flow before manually adding a CNAME; DNS alone does not register the hostname with Pages.

An apex domain must be a zone in the same Cloudflare account as the Pages project. A subdomain can use the required CNAME to the project's `pages.dev` hostname. Follow [Cloudflare's custom-domain instructions](https://developers.cloudflare.com/pages/configuration/custom-domains/) for the relevant DNS setup.

After activation, verify HTTPS, direct loading of a nested guide, search, images and a missing-page URL.

## GitHub integration

Use these Pages settings:

| Setting | Value |
| --- | --- |
| Root directory | `website` |
| Build command | `npm ci && npm run check && npm run build` |
| Output directory | `dist` |
| Node version | `24` |
| Environment | `SITE_URL=https://beamng-cad.mcneds.dev` |

Keep the framework lockfile committed. Pages manages deployment in this mode; the build command should not run `npm run deploy`.

Commit saved datasets and selected public assets. Deployment needs no local `docs/evidence/`, CAD exports or recordings; implementation evidence checks need the full repository checkout. See [what belongs in Git](/contributors/documentation/#what-belongs-in-git) for export commands.

## Release checklist

- Production checks and browser tests pass.
- The canonical origin is the intended hostname.
- Only selected public assets are in the output.
- Domain/TLS and nested routes work after deployment.
- Retain the previous deployment for rollback through Cloudflare.
