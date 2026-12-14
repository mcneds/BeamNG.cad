# Private campaign dashboard

The Worker at [mochi.mcneds.dev](https://mochi.mcneds.dev/) serves one Discord owner. Pages, report data and report scripts require the owner session. Writes use the separate publisher credential. Local generation and the regression suites run without credentials.

## Campaign pages

After owner sign-in, `/campaigns/` lists registered campaigns. The dashboard polls for shared-main updates every five minutes. The refresh pins the file index, manifests, page files and checkpoints to one public commit. A malformed page or missing required input leaves the last complete registry and its observation time in place. The directory marks an overdue synchronization and keeps the Mochi and Automation API links available while the registry initializes.

For authenticated GitHub reads, set `CAMPAIGN_GITHUB_READ_TOKEN` as a secret on the existing Worker. Use a fine-grained token scoped to `mcneds/BeamNG.cad` with read-only Contents access. The token goes only to the GitHub repository API. The Worker checks that the repository is public, reads file contents at the same pinned commit and refuses redirects. Failed upstream requests preserve the last complete registry.

The Windows workstation publisher can also refresh the registry and campaign work. `Publish-CampaignReports.ps1` resolves public main with anonymous Git in an isolated local Git store, then generates and publishes both reports from that commit. It uses the existing publisher credential protected by Windows DPAPI in `config/mochi-dashboard/MOCHI_PUBLISH_TOKEN.dpapi` under development storage. Run with `-Preview` to generate both reports without publishing. Each report has its own acknowledgment and durable record. The registry endpoint `/api/publish/campaign-registry` rebuilds the snapshot from verified commit, tree and blob objects, refuses stale observations, and acknowledges the accepted commit in `X-Campaign-Registry-Digest`. The proof is limited to 512,000 bytes per publication and is discarded after validation.

For continuous updates on this workstation, run the script every five minutes under the Windows account that owns the publisher credential and the registered campaign slices. Pass `-DevelopmentRoot` if the task does not inherit `BEAMNG_CAD_DEV_ROOT`. Run from a reviewed checkout, with Git, Node 22.12 or newer, and Python available to the task. The scheduled Worker refresh still runs when the workstation is offline. The campaign work report then shows the last complete observation.

Register ordinary campaigns through the [campaign Git workflow](../../campaigns/README.md#campaign-reports). Each registered area resolves to one report. Mochi keeps the `/campaigns/mochi/` page and the `mochi` store behind `/api/status`. Automation API keeps the `/campaigns/automation-api/` page and its legacy `architecture` store behind `/api/architecture`. Their old hash links keep working. The `campaign-registry` and `campaign-work` stores have independent revision and observation records. The engineering architecture area reads the latter through its registered page.

## Reproduce reports

Run from the repository root and capture output in the development run directory. For offline verification use committed input SHAs, the synthetic SQLite fixture in `tests/test_dashboard_producers.py`, and an explicit UTC observation time. Treat private reports as local artifacts.

| Report | Declared inputs and behavior |
| --- | --- |
| Registry | `node tools/mochi_campaign/dashboard/registry-report.mjs REVISION` reads normal tracked files from one commit. Manifests declare their Markdown or JSON checkpoint. Optional `page.json` and `dashboard.json` control the card, sections and reviewed facts. A fact cites an existing file within its own campaign area. Missing optional facts produce no verified claims. |
| Architecture inventory and workflow queue | `python -B tools/mochi_campaign/dashboard/campaign_work.py --revision REVISION --database DATABASE --observed UTC` reads `ARCHITECTURE.md`, the scenario declarations, control catalog and optional landing receipt at the given commit. The receipt earns a historical entry only when its Git tree and ancestry match. A read-only query supplies state counts, public PR numbers and elapsed intervals from the given slice database. The report omits local branches, paths, next actions, outcomes and native references. The Worker accepts complete snapshots or matching digest heartbeats at `/api/publish/campaign-work` and acknowledges the accepted digest through `X-Campaign-Work-Digest`. |
| Automation API | `python -B tools/api_campaign/report.py` reads the maintained checkpoint, its pinned evidence and receipts, the button and operation catalogs, the capability wishlist and `GOAL.md`. It emits the existing milestone fields with an optional roadmap. `--milestones-only` produces the earlier contract. Missing or mismatched milestone evidence remains failed. Missing or stale final review evidence keeps completion pending. A reviewed same-checkpoint publication can supply a new `--observed` UTC time. |
| Handbook | The registered handbook page reads its current public checkpoint. It supplies the shared decision and next review and needs no specialized media inputs. |

The existing API checkpoint launcher publishes milestones by default. For a reviewed roadmap publication, use `Publish-Checkpoint.ps1 -Roadmap -Observed UTC` with an observation later than the stored checkpoint. A full payload cannot change the accepted snapshot under the same digest, and a matching heartbeat advances only its observation time.

The #98 recovery references are `53fdb55` and `e12a223` for registry discovery and campaign work, `ce78d46` and `fb48a2e` for the API roadmap, and `4d73f25` for the deferred specialized documentation inputs. The architecture projection accepts the earlier scenario lists and the operation and factory maps introduced in #115. Both produce the same list-shaped report inventory. The API controls describe the current catalog and wishlist. Their appearance in a report grants no workflow or native qualification credit. The API and Mochi clients retain their last rendered report across an interrupted or invalid fetch.

## Deferred assets and operation

The specialized documentation report remains deferred. Its historical JSON input at `tools/documentation_campaign/checkpoint.json` has no maintained, reviewed replacement for its earlier contract. The historical images `doc-driveline.webp`, `doc-hub.webp`, `doc-mate.webp`, `doc-menu-before.png` and `doc-menu-after.png` remain outside the public source. Recover that report after approving a reproducible checkpoint, each asset's source and license, and a visible-content review for private CAD, machine paths and personal information. An owner-only route does not restrict GitHub access to checked-in assets.

The Mochi driving publisher, workstation installation and credential lifecycle are separate operational dependencies. The existing driving route continues to use its established contract and durable record. Reviewed source recovery is a prerequisite to any separately authorized deployment.

## Verify

From the repository root, run the Worker and report clients against synthetic stores, responses and DOM nodes. The checks use Node's built-in test runner and need no credentials, native application or external service. Hosted Verify runs the same command.

```sh
node --test tools/mochi_campaign/dashboard/worker.test.mjs tools/mochi_campaign/dashboard/report-ui.test.mjs
python -B -m unittest discover -s tests -p test_dashboard_producers.py
python -B -m unittest discover -s tests -p test_api_progress.py
```
