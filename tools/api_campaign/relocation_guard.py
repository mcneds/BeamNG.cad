"""Deny original-input reads in the relocation verifier and its Python workers."""
import json
import os
from pathlib import Path
import sys


def install():
    guard = Path(os.environ["BEAMNG_CAPTURE_AUDIT"])
    roots = set(json.loads((guard / "roots.json").read_bytes()))
    log = guard / (str(os.getpid()) + ".jsonl")
    stream = log.open("a", encoding="utf-8", buffering=1)

    def record(event, value):
        stream.write(json.dumps([event, value]) + "\n")

    record("started", sys.argv[0])

    def audit(event, params):
        if event == "subprocess.Popen":
            record("child", str(params[1]))
        if event not in ("open", "os.listdir", "os.scandir") or not params or not isinstance(params[0], (bytes, str)):
            return
        path = os.path.normcase(os.path.abspath(os.fsdecode(params[0])))
        while path:
            if path in roots:
                record("denied", str(params[0]))
                raise PermissionError("Original vehicle input unavailable during relocation check: " + path)
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent

    sys.addaudithook(audit)
