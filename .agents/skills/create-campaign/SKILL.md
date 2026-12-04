---
name: create-campaign
description: Create or adopt a project-area campaign with a resumable checkpoint, ownership and configurable Git workflow. Use for a sustained engineering area with multiple reviewable outcomes.
---

Read the relevant architecture row and run `python tools/campaigns/campaign.py audit`. Reuse an existing area when its goal, evidence and owner fit. For a one-off fix, use the `fix` slice workflow directly.

Identify the first independently verifiable outcome, its acceptance evidence, owned and shared paths, and an existing concise procedure. Run `create` on a setup topic branch. Pass `--checkpoint` to adopt an existing decision record in place. Inspect the resulting manifest and effective rules. Select check names that a trusted GitHub Actions job actually supplies for the PR revision. Keep native receipts and parity decisions in the domain procedure. Document which reviewer can verify their provenance.

Review the setup PR into main. Use `start` for each implementation slice and `resume` when returning to it. Complete each verified slice via the shared workflow in [the operating guide](../../../tools/campaigns/README.md).
