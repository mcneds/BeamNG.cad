---
name: mochi-campaign-realignment
description: Reassess the active Mochi driving verification campaign at the start of each campaign turn and record decision-changing evidence as it arrives.
---

# Mochi campaign realignment

Check the agent-message board at campaign startup and before closing a checkpoint for shared replay handoffs. Verify the reported revision in this checkout. For ordinary saved maneuver recordings use the [documented recording.reduceBatch command and existing scorer](../../../tools/mochi_campaign/README.md#replay-archived-recordings). Record the batch-index receipt, elapsed time and any extra steps. Use the fixture reader for auxiliary node or shock channels and report a coverage gap with the repeat ID, expected and observed channels, and evidence path.

For a scored control/trial reserve batch, run `python tools/mochi_campaign/campaign.py reserve-decision RUN SCORE` and record its native pairwise verdict before closing that gate. Use the separate event and vehicle criteria for broader acceptance.

Write one-off scripts and raw logs under `BEAMNG_CAD_RUN_ROOT`. Put reusable checks under `tools/` with a scenario in the Python docstring or PowerShell `.SYNOPSIS`. Before closing a checkpoint, run `python tools/mochi_campaign/archive_placement.py` and resolve new archive paths created by your work.

Apply the [campaign routing rule](../../../AGENTS.md#routing-campaign-work) on every campaign turn. Read the goal. Use `python tools/mochi_campaign/campaign.py resume-campaign <checkpoint>` for continuations and linked insights. Verify the decision against the score or live job. The same CLI provides `watch-run` and `summarize-check`. Treat a status question as a request for visibility unless the owner gives new direction.

Execute the work yourself in the current thread, including independent implementation tasks and longer tests. Do not spawn a worker or hand off to another Astra session. Review the evidence and record the gate outcome, model, elapsed time and available turn usage in the existing checkpoint.

Carry an underway check through scoring under the existing [verification procedure](../../../tools/mochi_campaign/README.md). After a scored result and before choosing another trial, including within the same turn, reconsider the vehicle decision. What did this result change in light of earlier evidence? Which uncertainty now matters most to the campaign goal? Treat the checkpoint's next action as a proposal that the evidence can supersede.

On resume and after each score, use [transient-error-analysis](../transient-error-analysis/SKILL.md) for an unexplained dynamic miss or near miss, disagreement across sides or repeats, or a pass that hides a changed response such as a later peak or extra rebound. Start from the saved traces before proposing a tuning change or rerun. Reuse a prior diagnosis when it already explains the result under the same conditions.

Before launching a new trial, search the [key insights](../../../tools/mochi_campaign/key-insights.md) and prior campaign checkpoints for the proposed change and the quantity it aims to improve. If you find an earlier decision closing that hypothesis, cite it in the current checkpoint and compare the candidate, operating conditions and deciding measurement. Skip the repeat if the earlier decision still holds. To reopen the hypothesis, record what new evidence or changed condition could alter that decision and how the trial would test it.

Compare the most informative available actions, including reanalyzing a recording, checking a reference assumption, or pursuing a different open problem. For a proposed trial, identify plausible outcomes that would lead to different decisions and explain briefly why this trial is the best next use of campaign effort. If existing evidence settles the question, record the conclusion. If no available action can distinguish the remaining explanations or advance qualification, close this line of investigation and record what evidence would justify reopening it. Put that decision in the existing checkpoint so an automatic continuation can reuse it.

When evidence changes a decision, add one short, evidence-linked line to the relevant insights section. Give the scope, physical quantity or failed gate when it matters. Label an inference or unresolved alternative explicitly. Refine an existing line when a result supersedes it and retain the prior evidence link if it explains the correction. Keep routine runs, job IDs and next actions in checkpoints. A turn yielding no new insight needs no new line.

At that same checkpoint review, update the [campaign problem register](../../../tools/mochi_campaign/open-problems.json) when the active question changes or evidence opens, revises or resolves a campaign-wide problem. Keep its stable ID, update the evidence date, and record the measurement and closure criterion. Mark a problem resolved only when its deciding evidence satisfies that criterion.
