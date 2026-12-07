"""Short-lived workstation handoffs across development checkouts."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import time

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("list", "open", "post", "read", "close"))
    parser.add_argument("topic", nargs="?")
    parser.add_argument("message", nargs="?")
    parser.add_argument("--after", type=int, default=0, help="Return messages after this sequence")
    parser.add_argument("--wait", type=float, default=0, help="Seconds to wait for a new message")
    args = parser.parse_args()
    actor = os.getenv("CODEX_THREAD_ID") or os.getenv("CODEX_SESSION_ID") or os.getenv("BEAMNG_BOARD_ACTOR")
    root = os.getenv("BEAMNG_CAD_DEV_ROOT")
    if not root or not Path(root).is_absolute() or not Path(root).is_dir():
        parser.error("Configure BEAMNG_CAD_DEV_ROOT to use the shared workstation board.")
    if args.action != "list" and not args.topic:
        parser.error("Supply the handoff topic.")
    if args.action in ("open", "post", "close") and not actor:
        parser.error("Supply a persistent BEAMNG_BOARD_ACTOR for a client without a Codex thread ID.")
    if args.action in ("open", "post") and not (args.message or "").strip():
        parser.error("Supply a message.")
    if not 0 <= args.wait <= 60:
        parser.error("--wait accepts 0 to 60 seconds.")
    folder = Path(root) / "agent-board"
    folder.mkdir(exist_ok=True)
    db = sqlite3.connect(folder / "board.sqlite", timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS topics (topic TEXT PRIMARY KEY, owner TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS messages (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL REFERENCES topics ON DELETE CASCADE,
                actor TEXT NOT NULL, utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, message TEXT NOT NULL);
        """)
        if args.action == "list":
            return [dict(row) for row in db.execute("SELECT * FROM topics ORDER BY topic")]
        if args.action in ("open", "post", "close"):
            with db:
                db.execute("BEGIN IMMEDIATE")
                if args.action == "open":
                    if db.execute("SELECT 1 FROM topics WHERE topic=?", (args.topic,)).fetchone():
                        parser.error("Topic already open. Use post to reply.")
                    db.execute("INSERT INTO topics VALUES (?,?)", (args.topic, actor))
                topic = db.execute("SELECT owner FROM topics WHERE topic=?", (args.topic,)).fetchone()
                if not topic:
                    parser.error("Topic is closed or unknown.")
                if args.action == "close":
                    if topic["owner"] != actor:
                        parser.error("Only the opening agent can close the handoff.")
                    db.execute("DELETE FROM topics WHERE topic=?", (args.topic,))
                    return {"closed": args.topic}
                seq = db.execute("INSERT INTO messages(topic,actor,message) VALUES (?,?,?)",
                                 (args.topic, actor, args.message)).lastrowid
                return {"topic": args.topic, "seq": seq}
        deadline = time.monotonic() + args.wait
        while True:
            if not db.execute("SELECT 1 FROM topics WHERE topic=?", (args.topic,)).fetchone():
                return {"topic": args.topic, "state": "closed or unknown", "messages": []}
            rows = db.execute("SELECT seq,actor,utc,message FROM messages WHERE topic=? AND seq>? ORDER BY seq",
                              (args.topic, args.after)).fetchall()
            if rows or time.monotonic() >= deadline:
                return {"topic": args.topic, "state": "open", "messages": [dict(row) for row in rows]}
            time.sleep(min(0.25, max(0, deadline - time.monotonic())))
    finally:
        db.close()

if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=True))
