---
name: review-campaign-merge
description: Independently review an agent's campaign or instant-win PR at a pinned base and head and return a merge verdict that the repository owner can record.
---

Use a reviewer separate from the implementing agent. The reviewer can work locally with read-only access. The implementing agent owns fixes and publication through the owner's existing GitHub identity.

Obtain the PR number and full base and head SHAs. Inspect the merge diff and its callers, applicable path policies, tests, known review comments and any domain receipts. Verify the concrete behavior or challenge the evidence where it could change the verdict. Review changes introduced by the whole PR. On a follow-up, check the earlier findings against the current revision.

Return a JSON object following the [review receipt contract](../../../tools/campaigns/agent_review.py) with version 1, PR number, base and head, a stable reviewer role, summary, checks actually performed, outstanding findings and a verdict of approved or changes-requested. Keep machine paths and private evidence out of the public record. The owner-side agent submits it with `campaign.py record-review --file FILE`. A changed base or head requires a fresh verdict. An unresolved finding blocks approval.
