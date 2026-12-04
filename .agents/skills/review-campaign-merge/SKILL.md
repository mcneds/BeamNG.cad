---
name: review-campaign-merge
description: Independently review an agent's campaign or instant-win PR at a pinned base and head and return a merge verdict that the repository owner can record.
---

Use a reviewer separate from the implementing agent. The reviewer can work locally with read-only access. The implementing agent owns fixes and publication through the owner's existing GitHub identity.

Use the current implementer and one independent reviewer by default. Batch related findings into one assignment. Reuse those agents on revisions by sending the new head, what changed and the evidence to recheck. Add a specialist when a required reviewer role or a distinct engineering question needs one.

Start a new reviewer with a self-contained assignment and no inherited conversation (`fork_turns="none"` when available). Include the worktree, PR number, pinned base and head, applicable skill or procedure path, acceptance condition, prior receipt and relevant check or evidence paths. The reviewer reads the diff directly and opens additional files as needed. Keep full transcripts, raw logs and unrelated campaign history out of the brief. If a necessary fact lives only in chat, include that fact and its source.

Obtain the PR number and full base and head SHAs. Inspect the merge diff and its callers, applicable path policies, tests, known review comments and any domain receipts. Verify the concrete behavior or challenge the evidence where it could change the verdict. Review changes introduced by the whole PR. On a follow-up, check the earlier findings against the current revision.

Return a JSON object following the [review receipt contract](../../../tools/campaigns/agent_review.py) with version 1, PR number, base and head, a stable reviewer role, summary, checks actually performed, outstanding findings and a verdict of approved or changes-requested. Keep machine paths and private evidence out of the public record. The owner-side agent submits it with `campaign.py record-review --file FILE`. A changed base or head requires a fresh verdict. An unresolved finding blocks approval.

The agent coordinating the PR owns the review-to-fix handoff. When recording the receipt or refreshing the PR returns a `review_task`, assign every finding to the implementing agent in the registered worktree during the same turn. Reuse an existing worker for the same revision. For campaigns that route implementation to the current thread, that thread performs the fixes. Honor explicit local holds and a user's request for review only. In an ordinary implementation task the owner need only intervene for an actual decision, missing access or a change of scope.

The implementer checks the local head and working changes against the reviewed revision, preserves repairs already in progress, fixes confirmed defects and runs the applicable regression checks. If evidence contradicts a finding, send that evidence back to the reviewer for a new verdict. Mark the corrected revision ready, update the existing PR, and have a separate agent review its current base and head. Continue while findings are actionable. If progress requires unavailable evidence or a decision, record the blocker and next action on the slice.

After approval the active PR coordinator runs `python tools/campaigns/campaign.py land --merge` in the registered worktree. Read the pending reasons and wait 30 to 60 seconds between retries while required jobs or the trusted reporter finish. Inspect a failed job, repair and verify the revision, and obtain a fresh receipt for any changed base or head. After interruption or an uncertain network response, use `status --remote` to recover the result before retrying. Finish with the PR and the recorded merge SHA reachable on shared main. Honor an explicit hold or campaign manual-merge policy and record its next action.
