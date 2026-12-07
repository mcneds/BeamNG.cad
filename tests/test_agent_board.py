"""Cross-process delivery and cleanup of a workstation handoff."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLIENT = Path(__file__).resolve().parents[1] / ".agents/skills/agent-message/scripts/agent_board.py"


class AgentBoardTest(unittest.TestCase):
    def test_simultaneous_open_has_one_owner_and_one_initial_message(self):
        with tempfile.TemporaryDirectory(prefix="agent board ") as work:
            actors = ("first-opener", "second-opener")
            processes = [
                subprocess.Popen([sys.executable, "-B", str(CLIENT), "open", "shared", "claim"],
                                 env=dict(os.environ, BEAMNG_CAD_DEV_ROOT=work, CODEX_THREAD_ID=actor),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                for actor in actors
            ]
            try:
                outputs = [process.communicate(timeout=10) for process in processes]
            finally:
                for process in processes:
                    if process.poll() is None:
                        process.kill()
                        process.communicate(timeout=10)
            successes = [i for i, process in enumerate(processes) if process.returncode == 0]
            self.assertEqual(len(successes), 1, outputs)
            winner = actors[successes[0]]
            loser = 1 - successes[0]
            self.assertIn("Topic already open", outputs[loser][1])
            self.assertGreater(json.loads(outputs[successes[0]][0])["seq"], 0)
            reader = dict(os.environ, BEAMNG_CAD_DEV_ROOT=work, CODEX_THREAD_ID="reader")
            listed = subprocess.run([sys.executable, "-B", str(CLIENT), "list"], env=reader,
                                    capture_output=True, text=True, timeout=10, check=True)
            self.assertEqual(json.loads(listed.stdout), [{"topic": "shared", "owner": winner}])
            read = subprocess.run([sys.executable, "-B", str(CLIENT), "read", "shared"], env=reader,
                                  capture_output=True, text=True, timeout=10, check=True)
            messages = json.loads(read.stdout)["messages"]
            self.assertEqual([(item["actor"], item["message"]) for item in messages], [(winner, "claim")])

    def test_receive_acknowledge_and_remove_topic(self):
        with tempfile.TemporaryDirectory() as work:
            def call(actor, *args, check=True):
                return subprocess.run([sys.executable, "-B", str(CLIENT), *args],
                                      env=dict(os.environ, BEAMNG_CAD_DEV_ROOT=work, CODEX_THREAD_ID=actor),
                                      capture_output=True, text=True, timeout=10, check=check)

            call("installer", "open", "cad", "holding lease A")
            self.assertEqual(json.loads(call("capture", "list").stdout)[0]["owner"], "installer")
            message = json.loads(call("capture", "read", "cad").stdout)["messages"][0]
            call("capture", "post", "cad", "paused")
            ack = json.loads(call("installer", "read", "cad", "--after", str(message["seq"]), "--wait", "1").stdout)
            self.assertEqual([(m["actor"], m["message"]) for m in ack["messages"]], [("capture", "paused")])
            self.assertNotEqual(call("capture", "close", "cad", check=False).returncode, 0)
            call("installer", "close", "cad")
            self.assertEqual(json.loads(call("capture", "list").stdout), [])
            self.assertEqual(json.loads(call("capture", "read", "cad").stdout)["messages"], [])
            self.assertNotEqual(call("capture", "post", "cad", "late", check=False).returncode, 0)
