# beamng.cad documentation

The handbook uses Astro Starlight and requires Node.js 22.12+; CI uses Node 24. Run commands from this directory.

```powershell
npm ci
npm run dev
```

Open the printed local URL. Edit Markdown in `src/content/docs/`; sidebar groups follow its directories. Use MDX only when framework components are needed. The application and SolidWorks are not required to build the site.

## Validate and preview

```powershell
npm run check
npm run build
npx playwright install chromium
npm test
npm run preview
```

Search works against the production build. `build` validates generated links, anchors, assets and search output. Playwright tests start and stop their own production preview. Build artifacts and browser results are ignored.

## Review a complete PR preview

The **Verify → handbook** job retains the complete `dist/` as an artifact named
`handbook-pr-<PR>-<actual-checkout-SHA>`. Download and extract that artifact, then
serve the extracted directory over HTTP:

```powershell
python -m http.server 4321 --bind 127.0.0.1 --directory '<extracted directory>'
```

Open `http://127.0.0.1:4321/`. `/preview-build/` identifies the actual checkout,
PR head, PR base and build time; `/preview-build.json` also records every output
file's hash. Keep the whole artifact together, including `_astro/`, fonts,
`assets/` and `pagefind/`. A browser opened directly on an HTML file cannot test
the complete site correctly.

CI preserves GitHub's PR merge checkout. For an exact PR head preview, use a clean
full repository worktree at that head, install with `npm ci`, then replace the
two SHA placeholders below with the complete PR commits:

```powershell
npm run preview:build -- --pr=107 --head=FULL_PR_HEAD_SHA --base=FULL_PR_BASE_SHA --archive=../artifacts/preview-107.tar.gz
npm test -- tests/site.spec.ts tests/math-handbook.spec.ts
npm run preview
```

The build refuses a different checkout or uncommitted source changes, runs the
canonical check/build commands, and archives only the resulting static site.
Choose a fresh archive path for each run; existing archives are preserved.
Extract a local archive with `tar -xzf <archive> -C <empty directory>`, then use
the HTTP command above. `npm run check:preview` checks provenance, archive
completeness and deployment refusal without Cloudflare access.

## Deploy to the existing Pages project

Production uses `beamng-cad.mcneds.dev` and Pages project `beamng-cad-docs`, with
[mcneds/BeamNG.cad](https://github.com/mcneds/BeamNG.cad) as its source repository.
Keep its existing hosting and custom domain. The production Git integration uses
root `website`, build `npm ci && npm run check && npm run build`, output `dist`,
Node 24, and `SITE_URL=https://beamng-cad.mcneds.dev`. Do not run a deployment
script during a Pages build.

For a PR preview, the deployment guide documents `npm run deploy:preview` with
an explicit `pr-<PR>-<full-checkout-SHA>` branch and full commit. It verifies the
artifact and the existing project's live production branch before uploading.
The GitHub PR verification job has no deployment credentials and does not upload
to Cloudflare.

The existing production `npm run deploy` command still checks and builds before
uploading `dist/`; it now uses the same canonical npm commands as CI. See
[Deployment](src/content/docs/contributors/deployment.md) for its environment
configuration and [Maintenance](src/content/docs/contributors/documentation.md)
for reviewed input and asset requirements.

Commit website source, `package-lock.json`, `src/data/` and selected `public/`
assets. Ignore `dist/`, dependencies, caches, test output and `.env`. Keep raw
engineering evidence and source archives outside the distributed site.

## Content boundaries

Use ordinary Astro scripts and browser custom elements for interactive diagrams; they need no UI framework or `client:` directive.

See `src/components/explainers/` for the visuals. The frame explorer uses Three.js WebGPU/TSL with WebGL2 fallback, on-demand rendering, and nine actual CGAL parameter sweeps from the exported Mochi frame. It follows the proxy, grid boundary, projection, weld, structural graph and bracing. Calibration and mate diagrams use fingerprinted solver outputs. Add new UI screenshots once the generation workflow and its controls are stable.

Keep numeric claims, settings and figures within `data-doc-evidence` scopes. Run `npm run docs:check` to detect source changes, update the affected content, then record the review with `npm run docs:review -- --group=<group>`. Preserve historical measurement dates.

The historical verification chart uses selected fields in `src/data/checkpoint.json`. From the full project checkout, refresh them with `node scripts/extract-explainer-evidence.mjs`; review the dated caption and source hashes together. The normal build needs only the committed extract, never raw recordings.

Keep full local evidence, logs, CAD files and working project data outside the build.

Preserve `package-lock.json` and rerun checks after framework upgrades.

The `postcss-nested` override to 7.0.2 allows the patched selector parser (7.1.6) to replace the older transitive dependency used by Expressive Code. Reassess the override when upstream dependencies include the fix.
