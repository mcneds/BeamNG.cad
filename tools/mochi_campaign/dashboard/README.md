# Personal Mochi campaign dashboard

The Worker at [mochi.mcneds.dev](https://mochi.mcneds.dev/) serves one Discord owner. Its workstation publisher reads evidence under `artifacts/mochi-driving-campaign` once a minute. Installation and publishing use the repository's Windows development storage. No campaign or add-in command invokes the publisher.

## What the report covers

Current activity uses the newest campaign checkpoint (following its continuation), target, freeze, isolated job location, or scored driving decision. Use `--checkpoint PATH` with `publish.py` to choose a checkpoint branch. A linked completed score supersedes a stale job reference. Receipt counts use the campaign's job and session identity checks. An isolated control/trial reserve plan supplies the planned count. The dashboard shows checkpoint time separately from last workstation contact.

Recent trials covers the latest 30 native driving decision files with a boolean `passes_listed_checks` verdict. Path gains compare the trial with its control against the CAD reference. Recorded next checks come from the trial target. A scored candidate and an accepted vehicle are separate decisions. The publisher includes an explicitly recorded retained-build checkpoint when present. New scorer formats can add a projection in `publish.py`. Private paths, raw receipts, logs and vehicle files stay on the workstation.

The publisher uploads a summary when its digest changes and sends a small heartbeat otherwise. The Worker preserves the last complete report while the workstation is offline. The page polls every 30 seconds and marks contact overdue after three minutes.

Ordinary driving accuracy uses the dated upper-pickup qualification decision and its SHA-256-verified reserve error table. Each bar counts a maneuver and signal once when both accepted-build repeats meet the channel's absolute RMS error tolerance. Each mass reference has its own counts. Launch and brake values come from the same qualification decision. The real-car launch comparison uses [Mochi CVT Tuning Data, Acceleration Testing C4:P6](https://docs.google.com/spreadsheets/d/16VkuoPE55YSEAQMk1SyMRO1UMH84Ggd930pCmsmn5xc/edit). Update the named build and evidence together when a successor qualifies.

Open problems come from the [reviewed register](../open-problems.json). Key learnings use the current wording and topic order in [campaign insights](../key-insights.md). The initial learning view selects findings citing an active-problem evidence file or the latest scored trial’s directory. Choose **All topics** to browse the full collection. Evidence labels open the associated dashboard trial when available. External and workstation evidence targets stay out of the report.

## Deploy and operate

Use the Wrangler installed with the handbook dependencies. Sign in to the Cloudflare account that owns the active `mcneds.dev` zone. From the repository root in PowerShell, deploy and start publishing:

```powershell
& .\tools\mochi_campaign\dashboard\Deploy-Dashboard.ps1
& .\tools\mochi_campaign\dashboard\Start-Publisher.ps1 -Once
& .\tools\mochi_campaign\dashboard\Install-Publisher.ps1
```

The installer starts a windowless Python publisher under the owner's Windows account. It starts at sign-in and the scheduler retries every minute while the owner is signed in. Overlapping triggers reuse the running task. A short console-free PowerShell process initializes development storage and unlocks the user-bound credential. The run directory holds `publisher.log`. To pause updates deliberately, disable the task and then stop it. To resume, enable and start it. The latest stored snapshot survives a restart.

Under **OAuth2 → Redirects** in the Discord application, register `https://mochi.mcneds.dev/auth/callback`. Set `MOCHI_DISCORD_CLIENT_ID`, `MOCHI_DISCORD_CLIENT_SECRET` and `MOCHI_DISCORD_OWNER_ID` in the local process or Windows user environment. Run `Deploy-Dashboard.ps1 -EnableDiscord`. A deployment without that switch preserves previously configured Discord secrets. To lock an existing deployment, remove the owner ID Worker secret. The session check requires that setting on every request.

The Worker requests Discord's `identify` scope and verifies the returned user ID before issuing a seven-day secure, HTTP-only session. The workstation has a separate write credential. Local publisher and session keys are encrypted with Windows user DPAPI under the development root. Secrets transfer to Wrangler over stdin.

## Verify

From the repository root, initialize the storage launcher in the same shell as each test run. The publisher preview reads local evidence without contacting Cloudflare.

```powershell
. .\tools\Enter-DevelopmentStorage.ps1 -RunName mochi-dashboard-check
python -B -m unittest discover -s tests -p test_mochi_dashboard.py
node --test tools/mochi_campaign/dashboard/worker.test.mjs
python -B tools/mochi_campaign/dashboard/publish.py --preview
```
