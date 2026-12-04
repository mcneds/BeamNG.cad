---
name: create-campaign
description: Create or adopt a project-area campaign with a resumable checkpoint, ownership and configurable Git workflow. Use for a sustained engineering area with multiple reviewable outcomes.
---

Read the relevant architecture row and run `python tools/campaigns/campaign.py audit`. Reuse an existing area when its goal, evidence and owner fit. For a one-off fix, use the `fix` slice workflow directly.

Identify the first independently verifiable outcome, its acceptance evidence, owned and shared paths, and an existing concise procedure. Run `create` on a setup topic branch. Pass `--checkpoint` to adopt an existing decision record in place. Inspect the resulting manifest and effective rules. Select check names that a trusted GitHub Actions job actually supplies for the PR revision. Keep native receipts and parity decisions in the domain procedure. For specialized review, set `agent:<reviewer-role>` and describe the evidence that role must inspect. Reviewers operate behind the existing owner's GitHub account.

Land the independently reviewed setup PR with `land --merge` and confirm its SHA on main. New campaigns enable reviewed landing by default. Pass `create --manual-merge` when the owner requests manual landing for the area. Use `start` for each implementation slice and `resume` when returning to it. Complete each verified slice via the shared workflow in [the operating guide](../../../tools/campaigns/README.md).
