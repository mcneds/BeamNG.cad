# Campaign Git workflow

A campaign lands in milestones throughout its lifetime. Choose the acceptance question a reviewer can settle, then group the related commits, fixes, tests and decision evidence in one PR from shared main. Publish when the result is useful on its own and the applicable checks pass. If the next task needs a different acceptance decision, give it a new slice. A one-off fix can use the same workflow under `fix`.

For example, a recorder change, its regression fixture and the scored comparison that validates its output belong in one review. Once that measurement is trustworthy and useful independently, land it. A later vehicle change evaluated with the recorder has its own acceptance question. If the recorder still needs a moving control to establish that it works, keep that evidence in the recorder slice. Commit count and elapsed time alone do not decide when to split.

Run commands from the relevant worktree. On this workstation start the project development-storage launcher in the same shell before creating worktrees or running verification. The CLI uses Git, Python 3.10+ and the standard library. GitHub operations use the existing Git credential helper or GH_TOKEN.

Use `python tools/campaigns/campaign.py resume mochi` to read the current checkout's registered checkpoint and verify its selected score. This form works offline without a local slice. Resuming an existing slice by name uses its registered worktree. If the shell denies the command, report that first error. If the score is missing, restore the pinned file or pass `--evidence-root PATH` for its archive directory. A digest mismatch requires checking which revision produced the file.

A JSON checkpoint can select a score with `resume_receipt`. Its `archive` is a repository-relative directory, its `path` names a key in the checkpoint's `evidence` SHA-256 map, and its `measurements` map gives an ordered list of JSON field names for each numeric output. Include units in output names. The reader uses the checkout's archive, or the primary checkout's archive when the linked worktree has none. It hashes and parses the same bytes. Update the selection alongside the decision it supports. See the [Mochi checkpoint](../mochi_campaign/checkpoint.json) for a working example.

```powershell
$cli = 'tools/campaigns/campaign.py'
python $cli audit
python $cli create suspension --goal "Verify pickup loads" --first "Verify static load" --acceptance "Match the reviewed static fixture limits" --path 'tools/suspension/*' --procedure AGENTS.md
python $cli start suspension static-load --outcome "Verify static pickup load" --acceptance "Score the static fixture"
python $cli resume suspension static-load
python $cli check
python $cli mark ready "Static fixture passed in the referenced recording"
python $cli publish --body-file $reviewSummary
python $cli record-review --file $agentReview
python $cli land --merge
```

Set up the manifest on a topic branch, review and merge it before starting the first implementation slice. To bootstrap a setup branch use `start AREA setup --setup --outcome "Register the area" --acceptance "Manifest and checkpoint validate"`. On resume the CLI returns the original worktree. Switch to that directory for editing, checking and publishing. `check` evaluates committed revisions. `status` includes local dirt and the registered next action. Use `mark awaiting-evidence` or `mark blocked` with the exact next action for a handoff. The local SQLite registry lives in the Git common directory and is shared by this clone's worktrees. A checkpoint in Git carries durable engineering decisions across clones. Add the merged PR and landed SHA when next updating the area checkpoint.

The audit defaults to eight active slices, with verified work waiting longest first. Use `--history --limit 20` to include closed slices. Local timing starts when the agent records verification. Require named jobs from another PR workflow using `workflow-file.yml/job name`. The checker reads jobs from the latest matching pull-request workflow attempt on the reviewed head.

When adding a custom job, add its workflow's plain top-level `name` to the `workflow_run.workflows` JSON array in `.github/workflows/campaign-policy.yml`. Manifest validation checks that registration so the reporter refreshes when the job finishes. Give each open PR its own head commit. GitHub shares commit statuses across PRs that point to the same SHA, so the checker holds such PRs pending.

After confirming a merge, run `cleanup AREA SLICE` from another checkout to retire the registered worktree and local branch. Cleanup checks shared-main reachability, the original merged PR head, and tracked, untracked and ignored work before releasing the checkout.

Manifest version 1 has executable validation in `policy.py`. Each owned or shared pattern is a repository-relative case-sensitive glob. An asterisk matches across directories. Both names in a rename count. The base manifests determine all applicable areas, including the named branch owner. Candidate manifests and their procedure/checkpoint references are validated. Archived areas still protect their files. Campaigns can add current-revision GitHub Actions check names or required GitHub reviewer logins. A missing native verifier stays pending until an authorized runner reports its result for the head SHA. When a domain requires local evidence review, include the fixture identity, output digest and gate result in the PR and follow the referenced procedure.

The default target is main. A temporary integration exception needs a branch under `integration/`, owner, gate and ISO expiry. A reviewed merge there still needs promotion to main. For dependent work, prefer landing A before B. A draft stack may target A while developing B. Rebase B's own changes onto current main, retarget, verify and review before publishing it through the main workflow. Keep one owner per worktree. After a confirmed merge remove a clean, owned worktree with Git's normal worktree removal command.

`publish` pushes the current registered branch and creates or updates its PR. Pass a UTF-8 body file describing the change, diff review scope and verification. `land` reads the live PR and checks its approvals, required jobs, current base and merge result. `land --merge` requests a squash merge only when all affected campaigns permit automation and the configured main protections support it. The owner-side agent runs it after independent approval from the clean registered worktree. Read the pending reasons and retry after 30 to 60 seconds while CI or the trusted reporter finishes. Inspect and repair failed jobs. Reconcile a moved base, verify the revision and obtain fresh review. On interruption or an uncertain merge response, rerun `status --remote`. Finish when the slice reports `merged` and the actual squash SHA reachable on shared main. A merge to an integration branch reports `awaiting-promotion` until the reviewed promotion reaches main.

Existing campaigns, new campaigns and one-off `fix/SLICE` branches enable reviewed landing by default. A new `AREA/setup` branch must introduce its matching valid manifest. Use `create --manual-merge` or set the campaign's `autoMerge` to false for an explicit opt-out. Every affected base campaign must permit the merge. Leave an explicit user hold in place with `mark blocked` or `mark awaiting-evidence` and its next action.

## Campaign reports

The [campaign directory](https://mochi.mcneds.dev/campaigns/) gives each campaign a card that opens its report. The dashboard reads registered areas and their checkpoints from shared main every five minutes. The driving, documentation and automation reports also use their existing specialized evidence sources.

To tailor a card and its report, place an optional `page.json` beside `campaign.json`. Provide a plain-text `title` and `summary`. An optional `sections` array adds ordered report sections, each with a plain-text `heading` and `text`. For example:

```json
{
  "title": "Brake validation",
  "summary": "Stopping distance and heading error across repeated brake tests.",
  "sections": [
    {"heading": "Reading the comparison", "text": "Each pair uses the same initial speed and tire configuration."}
  ]
}
```

Keep current results in the checkpoint or report's evidence feed. Areas without a page file use their registered goal and checkpoint. Open the card after synchronization to verify the report.

## Agent review follow-up

A `changes-requested` receipt returns a `review_task` with the PR, reviewed revisions and every open finding grouped by reviewer. The active PR coordinator assigns it to the implementing agent, verifies the repair and republishes to the same PR, then requests a fresh independent review. `status --remote` recovers the task from GitHub after interruption. The slice records `changes-requested` and the Codex hook prompts an active agent to finish the handoff. An idle workstation picks up the task when the campaign resumes. An explicit local hold stays in force until its owner clears it.

Closing an unmerged PR releases the slice's campaign slot on remote refresh. To set unfinished work aside locally, use `mark abandoned` with the reason. Its worktree and history stay available. Explicitly resume the slice to reacquire a slot. Cleanup still preserves all pre-existing ignored files, including caches created by older CLI versions.

`land` returns exit code 2 while a PR or its promotion is pending, 1 for an operation error, and 0 for an eligible or confirmed merge. `land --merge` returns 0 only for a confirmed merge on shared main. Pending output identifies missing reviews, current jobs, local holds or a pending policy status.

## Server rollout

After installation on default main, the trusted reporter evaluates open PRs on updates, Verify completion and review changes. A PR comment containing `/campaign-check` refreshes a pending PR. It fetches Git objects and runs the reporter from shared main. Use the review-campaign-merge skill to obtain an independent agent verdict on the exact base and head. The publishing agent records the result as an owner-authored PR comment using `record-review`. GitHub authenticates the owner, and the owner attests to the separate review. The receipt includes actual checks and unresolved findings. A newer verdict from the same role supersedes the older one. A new base or head requires a fresh review. Campaigns can require specific agent roles such as `agent:parity-review`. Additional GitHub reviewer logins are optional. Enable the status requirement after a live pilot.

For a single-account setup, require a PR with zero required GitHub-user approvals, current branches, administrator enforcement, and required contexts `campaign-policy`, `add-in`, `python` and `handbook` on main. The policy status enforces the recorded agent review. Select GitHub Actions as the trusted source for required statuses. The local merge command checks these protections before submitting the squash request. The reporter only posts status. A fresh clone sees GitHub PRs but has its own local slice registry.

Use the create-campaign skill to register additional areas. Use audit-campaign at a milestone or when routing, direction or agent read cost needs review.
