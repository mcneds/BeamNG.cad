---
name: agent-message
description: Coordinate local agents across checkouts or chats when a shared workstation resource is busy, another agent owns a pending action, or a handoff needs acknowledgment. Uses a temporary board on the development drive.
---

# Agent handoffs

Use `scripts/agent_board.py` from this skill directory. All participating sessions on the workstation use the same configured `BEAMNG_CAD_DEV_ROOT`. The client uses the calling Codex thread ID; human or test clients can set `BEAMNG_BOARD_ACTOR` to their own stable name when a thread ID is absent.

- At the start of shared-resource work and when blocked, run `python -B scripts/agent_board.py list` and read the matching topic. Join an existing conversation with `post TOPIC "message"`. Open one with `open TOPIC "request and intended recipient"` when needed. Include the resource, lease or run ID, requested action and a return condition.
- Read replies with `read TOPIC`. To wait, pass `--after SEQ --wait 30`, using the last sequence you saw. Continue independent work. The board is polled by participating agents. A post alone does not wake an idle chat.
- Acknowledge only actions you actually took. On handoff, the current owner releases the real lease and confirms it; the receiving agent acquires that lease before acting. A board message, elapsed wait or silence grants no resource ownership. Raw clients must acknowledge a pause before an exclusive window is claimed.
- Keep proof in the run directory. Post its path and who has the next action. When the intended recipient confirms receipt and the handoff is finished, the agent that opened the topic runs `close TOPIC`. Closing deletes its messages. The shared database is outside Git.
