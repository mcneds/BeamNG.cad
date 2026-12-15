# Campaign Git workflow

A campaign lands in milestones throughout its lifetime. Choose the acceptance question a reviewer can settle, then group the related commits, fixes, tests and decision evidence in one PR from shared main. Publish when the result is useful on its own and the applicable checks pass. If the next task needs a different acceptance decision, give it a new slice. A one-off fix can use the same workflow under `fix`.

For example, a recorder change, its regression fixture and the scored comparison that validates its output belong in one review. Once that measurement is trustworthy and useful independently, land it. A later vehicle change evaluated with the recorder has its own acceptance question. If the recorder still needs a moving control to establish that it works, keep that evidence in the recorder slice. Commit count and elapsed time alone do not decide when to split.

Run commands from the relevant worktree. On this workstation start the project development-storage launcher in the same shell before creating worktrees or running verification. The CLI uses Git, Python 3.10+ and the project-map validator (`python -m pip install -r tools/requirements-project-map.txt`). GitHub operations use the existing Git credential helper or GH_TOKEN.

Use `python tools/campaigns/campaign.py resume mochi` to read the current checkout's registered checkpoint and verify its selected score. This form works offline without a local slice. Resuming an existing slice by name uses its registered worktree. If the shell denies the command, report that first error. If the score is missing, restore the pinned file or pass `--evidence-root PATH` for its archive directory. A digest mismatch requires checking which revision produced the file.

A JSON checkpoint can select a score with `resume_receipt`. Its `archive` is a repository-relative directory, its `path` names a key in the checkpoint's `evidence` SHA-256 map, and its `measurements` map gives an ordered list of JSON field names for each numeric output. Include units in output names. The reader uses the checkout's archive, or the primary checkout's archive when the linked worktree has none. It hashes and parses the same bytes. Update the selection alongside the decision it supports. See the [Mochi checkpoint](../mochi_campaign/checkpoint.json) for a working example.

Run both `start` examples from the root of the original clone. Choose a different unused sibling directory for each `--worktree` path. If you use [development storage](../Enter-DevelopmentStorage.ps1), start a fresh run for each new slice and omit `--worktree` to use that run's `source` directory. Explicit paths must stay under `BEAMNG_CAD_DEV_ROOT` when it is set.

For a new area, register its setup slice first.

```powershell
$cli = 'tools/campaigns/campaign.py'
python $cli audit
python $cli start suspension setup --setup --worktree ../suspension-setup --outcome "Register the area" --acceptance "Manifest and checkpoint validate"
```

Switch to the returned worktree and create the manifest and checkpoint there:

```powershell
$cli = 'tools/campaigns/campaign.py'
python $cli create suspension --goal "Verify pickup loads" --first "Verify static load" --acceptance "Match the reviewed static fixture limits" --path 'tools/suspension/*' --procedure AGENTS.md
```

Commit and land the setup slice through the review workflow before starting the first implementation slice. Return to the original clone. Start the implementation in its own directory. Later, use `resume` to find that same worktree.

```powershell
$cli = 'tools/campaigns/campaign.py'
python $cli start suspension static-load --worktree ../suspension-static-load --outcome "Verify static pickup load" --acceptance "Score the static fixture"
python $cli resume suspension static-load
```

From the returned worktree, after implementing, verifying and committing the milestone:

```powershell
python $cli check
python $cli mark ready "Static fixture passed in the referenced recording"
python $cli publish --body-file $reviewSummary
python $cli record-review --file $agentReview
python $cli land --merge
```

On resume the CLI returns the original worktree. Switch to that directory for editing, checking and publishing. `check` evaluates committed revisions. `status` includes working-tree changes and the registered next action. Use `mark awaiting-evidence` or `mark blocked` with the exact next action for a handoff. The local SQLite registry lives in the Git common directory and is shared by this clone's worktrees. A checkpoint in Git carries durable engineering decisions across clones. Add the merged PR and landed SHA when next updating the area checkpoint.

The audit defaults to eight active slices, with verified work waiting longest first. Use `--history --limit 20` to include closed slices. Local timing starts when the agent records verification. Require named jobs from another PR workflow using `workflow-file.yml/job name`. The checker reads jobs from the latest matching pull-request workflow attempt on the reviewed head.

When adding a custom job, add its workflow's plain top-level `name` to the `workflow_run.workflows` JSON array in `.github/workflows/campaign-policy.yml`. Manifest validation checks that registration so the reporter refreshes when the job finishes. Give each open PR its own head commit. GitHub shares commit statuses across PRs that point to the same SHA, so the checker holds such PRs pending.

After confirming a merge, run `cleanup AREA SLICE` from another checkout to retire the registered worktree and local branch. Cleanup checks shared-main reachability, the original merged PR head, and tracked, untracked and ignored work before releasing the checkout.

Manifest version 1 has executable validation in `policy.py`. Each owned or shared pattern is a repository-relative case-sensitive glob. An asterisk matches across directories. Both names in a rename count. The base manifests determine all applicable areas, including the named branch owner. Candidate manifests and their procedure/checkpoint references are validated. Archived areas still protect their files. Campaigns can add current-revision GitHub Actions check names or required GitHub reviewer logins. A missing native verifier stays pending until an authorized runner reports its result for the head SHA. When a domain requires local evidence review, include the fixture identity, output digest and gate result in the PR and follow the referenced procedure.

CI scope comes from the same trusted base revision's [project map](../../project-map.json). [verification_scope.py](verification_scope.py) combines path requirements; candidate map edits cannot reduce their own checks. Existing regular Markdown assigned `prose` can omit the native build, numerical suite and installer packaging while retaining project-map, content, links, source evidence and handbook verification. Unknown profiles, new/deleted/renamed paths, mode changes, changed frontmatter, MDX, raw HTML and module statements use the full suite. Existing frontmatter must remain byte-for-byte unchanged for body-only edits. Policy and engineering paths are mapped to full verification. Any explicit area check selects the full suite and adds its own requirements; area reviewers remain required. Branch ownership participates in this decision. Integration PRs use main's classifier and policy, even if the integration branch changes its map. `python tools/campaigns/verification_scope.py --base origin/main --head HEAD` explains the selected profiles without running candidate code.

The protected `add-in`, `python` and `handbook` contexts remain present. Aggregate jobs fail if scope selection fails, a required build is missing, or a required job fails. They report success for deliberately omitted work only after a successful prose classification. Full policy also requires successful actual build and numerical jobs, so an incorrectly omitted build cannot hide behind an aggregate result. A skipped GitHub job alone never satisfies a policy check. A legacy base without the classifier takes the full route until the new policy is reviewed and merged.

The default target is main. A temporary integration exception needs a branch under `integration/`, owner, gate and ISO expiry. A reviewed merge there still needs promotion to main. For dependent work, prefer landing A before B. A draft stack may target A while developing B. Rebase B's own changes onto current main, retarget, verify and review before publishing it through the main workflow. Keep one owner per worktree. After a confirmed merge remove a clean, owned worktree with Git's normal worktree removal command.

`publish` pushes the current registered branch and creates or updates its PR. Pass a UTF-8 body file describing the change, diff review scope and verification. `land` reads the live PR and checks its approvals, required jobs, current base and merge result. `land --merge` requests a squash merge only when all affected campaigns permit automation and the configured main protections support it. The owner-side agent runs it after independent approval from the clean registered worktree. Read the pending reasons and retry after 30 to 60 seconds while CI or the trusted reporter finishes. Inspect and repair failed jobs. Reconcile a moved base, verify the revision and obtain fresh review. On interruption or an uncertain merge response, rerun `status --remote`. Finish when the slice reports `merged` and the actual squash SHA reachable on shared main. A merge to an integration branch reports `awaiting-promotion` until the reviewed promotion reaches main.

Existing campaigns, new campaigns and one-off `fix/SLICE` branches enable reviewed landing by default. A new `AREA/setup` branch must introduce its matching valid manifest. Use `create --manual-merge` or set the campaign's `autoMerge` to false for an explicit opt-out. Every affected base campaign must permit the merge. Leave an explicit user hold in place with `mark blocked` or `mark awaiting-evidence` and its next action.

## Campaign reports

The [campaign directory](https://mochi.mcneds.dev/campaigns/) gives each registered campaign a card that opens its report. The Worker checks shared main every five minutes and displays the last complete registry if synchronization fails. Mochi and Automation API use their existing independent stores. The handbook area uses its public checkpoint while the specialized documentation report awaits approved inputs. See the [dashboard report contract](../mochi_campaign/dashboard/README.md) for the local generation and verification commands.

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

The trusted reporter evaluates PRs after Verify or Windows installer progress and after a metadata-only PR/review bridge completes. It uses `workflow_run` so it does not depend on enabling the restricted `pull_request_target` event on a public repository. The bridge has no permissions, checkout, artifacts or agent invocation. The reporter fetches Git objects and executes only shared-main code; candidate code and workflow artifacts are never executed with status-writing permissions. Bridge completion refreshes all open eligible PRs so a closed or moved duplicate no longer leaves a shared head pending. A PR comment containing `/campaign-check` also refreshes the deterministic status.

An independent owner, member or collaborator can provide an ordinary GitHub approval on the current head. Self-approval, bot approval, stale approval and dismissed reviews do not satisfy that requirement. Outstanding authorized change requests and campaign-specific reviewers remain blocking. The branch must contain the current target revision. Conventional contributors need no agent receipt or campaign registration.

For explicitly authorized agent review, use the review-campaign-merge skill to obtain a separate agent's verdict on the exact base and head. The publishing agent records it as an owner-authored PR comment using `record-review`. The owner attests both to the independent review and its authorization. The receipt includes actual checks and unresolved findings; a newer verdict from the same role supersedes the older one. A new base or head requires a fresh receipt. Campaigns can require specific reviewer roles such as `agent:parity-review`. Neither PRs nor comments trigger paid agent execution. If an AI provider is unavailable, an eligible human review can satisfy the general requirement; otherwise review remains pending.

For a single-account setup, keep a required PR with zero required GitHub-user approvals, current branches, administrator enforcement, and required contexts `campaign-policy`, `add-in`, `python` and `handbook` on main. The policy status enforces independent human or authorized agent review and all selected checks. Select GitHub Actions as the trusted source for required statuses. The local merge command checks these protections before submitting the squash request. The reporter only posts status. Scoped verification does not require changing these protections or using an administrator bypass. A fresh clone sees GitHub PRs but has its own local slice registry.

Use the create-campaign skill to register additional areas. Use audit-campaign at a milestone or when routing, direction or agent read cost needs review.
