"""Reduce archived repeats in one interpreter and publish a scorer-readable batch index."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile


INDEX = "batch-index.json"
PLAN = "batch-plan.json"
NAME = re.compile(r"[a-zA-Z0-9_-]+-[1-9][0-9]*")


def checked_names(names):
    if not names or any(not isinstance(n, str) or not NAME.fullmatch(n) for n in names):
        raise ValueError("Select named maneuver repeats")
    if len(set(n.casefold() for n in names)) != len(names):
        raise ValueError("Duplicate recording in batch")
    return names


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    # The batch writer holds the directory lock. Readers see a complete document.
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


@contextmanager
def writer(root):
    root.mkdir(parents=True, exist_ok=True)
    if not (root / ".batch.lock").exists() and any(root.iterdir()):
        raise ValueError("Choose a fresh output directory or an existing pinned batch")
    with (root / ".batch.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError("Another process owns this batch") from error
        yield


def verified_repeat(root, pin, data, expected=None):
    folder = root / pin["recording"]
    path = folder / "reduction.json"
    raw = path.read_bytes()
    fingerprint = hashlib.sha256(raw).hexdigest()
    if fingerprint != (folder / "receipt.sha256").read_text(encoding="ascii").strip():
        raise ValueError("Changed reduction receipt: " + folder.name)
    receipt = json.loads(raw)
    if receipt["plan"] != pin or receipt["data"] != "channels.npz" or hashlib.file_digest(data, "sha256").hexdigest() != receipt["sha256"]:
        raise ValueError("Changed repeat inputs or reduced channels: " + folder.name)
    row = dict(recording=folder.name, receipt=folder.name + "/reduction.json",
               receiptSha256=fingerprint, channelsSha256=receipt["sha256"])
    if expected is not None and row != expected:
        raise ValueError("Batch index differs from repeat receipt: " + folder.name)
    return row, receipt


def reduce_batch(native, plant, output, recordings=None, protocol_repeats=None):
    from recording_reduction import plan, run
    if (recordings is None) == (protocol_repeats is None):
        raise ValueError("Provide either an explicit selection or a protocol repeat count")
    names = recordings
    if protocol_repeats is not None:
        if protocol_repeats < 1:
            raise ValueError("Repeat count must be positive")
        protocol = (native / "protocol.json").read_bytes()
        cases = json.loads(protocol)["cases"]
        names = [f"{case['id']}-{repeat}" for case in cases for repeat in range(1, protocol_repeats + 1)]
    pins = [plan(native, name, plant)[0] for name in checked_names(names)]
    for key in ("plant.npz", "protocol.json", "reference.json"):
        if len({p["hashes"][key] for p in pins}) != 1:
            raise ValueError("Shared batch input changed during planning: " + key)
    if protocol_repeats is not None and hashlib.sha256(protocol).hexdigest() != pins[0]["hashes"]["protocol.json"]:
        raise ValueError("Protocol changed during batch selection")
    batch = dict(version=1, operation="recording.reduceBatch", implementationSha256=sha(Path(__file__)), repeats=pins)
    reused = 0
    with writer(output):
        manifest = output / PLAN
        if manifest.exists():
            if json.loads(manifest.read_bytes()) != batch:
                raise ValueError("Reduction inputs, selection or implementation differ from the pinned batch plan")
        else:
            if any(path.name not in {".batch.lock", "batch-plan.tmp"} for path in output.iterdir()):
                raise ValueError("Existing batch output has lost its pinned plan")
            write_json(manifest, batch)
        rows = []
        index_path = output / INDEX
        scratch = output / ".batch-staging"
        if scratch.exists():
            if scratch.resolve().parent != output.resolve() or scratch.is_symlink():
                raise ValueError("Invalid batch staging directory")
            shutil.rmtree(scratch)
        for pin in pins:
            name = pin["recording"]
            if (output / name).exists():
                reused += 1
            else:
                if index_path.exists():
                    raise ValueError("Published batch is missing repeat " + name)
                scratch.mkdir(exist_ok=True)
                with tempfile.TemporaryDirectory(dir=scratch) as work:
                    staged = Path(work) / name
                    run(pin, native, plant, staged)
                    (staged / "receipt.sha256").write_text(sha(staged / "reduction.json"), encoding="ascii")
                    staged.rename(output / name)
            with (output / name / "channels.npz").open("rb") as data:
                row, _ = verified_repeat(output, pin, data)
            rows.append(row)
        if scratch.exists():
            scratch.rmdir()
        index = dict(version=1, operation=batch["operation"], planSha256=sha(manifest), repeats=rows)
        if index_path.exists():
            if json.loads(index_path.read_bytes()) != index:
                raise ValueError("Published index differs from the verified batch")
        else:
            write_json(index_path, index)
    return dict(index=str(index_path), indexSha256=sha(index_path), repeats=len(pins), reused=reused)


def scorer_inputs(index_path, protocol):
    import numpy as np
    root = index_path.parent
    index = json.loads(index_path.read_bytes())
    raw = (root / PLAN).read_bytes()
    batch = json.loads(raw)
    if (index["version"] != 1 or batch["version"] != 1 or index["operation"] != "recording.reduceBatch"
            or batch["operation"] != index["operation"] or hashlib.sha256(raw).hexdigest() != index["planSha256"]):
        raise ValueError("Invalid batch index or pinned plan")
    pins = batch["repeats"]
    names = checked_names([pin["recording"] for pin in pins])
    if [row["recording"] for row in index["repeats"]] != names:
        raise ValueError("Incomplete or reordered batch index")
    protocol_hash = sha(protocol)
    quality, channels = {}, {}
    for pin, row in zip(pins, index["repeats"]):
        name = pin["recording"]
        if pin["hashes"]["protocol.json"] != protocol_hash:
            raise ValueError("Scoring protocol differs from reduction plan")
        with (root / name / "channels.npz").open("rb") as stream:
            _, receipt = verified_repeat(root, pin, stream, row)
            quality[name] = receipt["quality"]
            if not quality[name]["flags"]:
                stream.seek(0)
                with np.load(stream, allow_pickle=False) as data:
                    channels[name] = dict(data)
    return quality, channels


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["recording.reduceBatch"])
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--plant", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--recordings", nargs="+")
    selection.add_argument("--protocol-repeats", type=int)
    args = parser.parse_args()
    try:
        print(json.dumps(reduce_batch(args.native, args.plant, args.output, args.recordings, args.protocol_repeats)))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"error": str(error)}))
        raise SystemExit(2)
