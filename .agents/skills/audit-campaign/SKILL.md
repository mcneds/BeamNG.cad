---
name: audit-campaign
description: Reassess a campaign's architecture, engineering direction, Git delivery and agent context cost against the current project and evidence.
---

For a project-wide reassessment, start with `python tools/campaigns/campaign.py audit --remote` and the relevant rows of ARCHITECTURE.md. Compare project priorities with active campaigns, ownership gaps, shared components and open PRs. Use `--inventory` only when unpublished or duplicate local work could change the decision. Select the most consequential mismatch for a closer look.

For one campaign run `python tools/campaigns/campaign.py audit --area ID` from its current source. Identify the goal, current decision, next action, owning architecture row and oldest verified work awaiting delivery. Open the referenced checkpoint and only the procedure section or score that can change the decision.

Test one realistic resume question. Record the files and bytes actually read before locating the next executable check. Report measured tokens only when the runtime supplies them. A small context packet is worthwhile only if it preserves fixture, acceptance, blocker and evidence identity.

When auditing delegation, sample a completed slice across its implementation and review threads. Record the number of agents and review rounds, first-request input, and cumulative cached input, uncached input and output where available. Cached input is included in total input. Compare equivalent work and record whether a fresh reviewer could reach a substantiated verdict from the short assignment. Keep usage measurements local.

Compare the latest verified outcome with the goal and ownership boundaries. Look for duplicated intake instructions, work crossing owners, expensive repeated reads, a stale gate, and completed slices waiting to land. Prioritize a specific change with its supporting evidence, expected saving or effect on direction, and a falsifiable follow-up check. Retain the current structure when the sample supports it. Record uncertainty about unavailable receipts or usage.

For a requested implementation, make the smallest reviewed change and repeat the same resume question. Treat changes to engineering acceptance or project priorities as proposals unless the owner already authorized them. Keep raw audit logs in the development run directory.
