"""Verify the pinned score named by a campaign checkpoint and return its selected measurements."""
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath

if __package__:
    from .policy import git
else:
    from policy import git


def beneath(root, name):
    if not isinstance(name, str) or not name or PureWindowsPath(name).anchor or ".." in PureWindowsPath(name).parts:
        raise ValueError(f"Expected a relative evidence path, got {name!r}")
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Evidence path escapes its root: {name}")
    return path


def final_checkpoint(path, *, root=None):
    visited = set()
    while True:
        canonical = path.resolve()
        if root is not None and not canonical.is_relative_to(root.resolve()):
            raise ValueError(f"Checkpoint escapes its worktree: {path}")
        if canonical in visited:
            raise ValueError(f"Continuation cycle at {path}")
        visited.add(canonical)
        record = json.loads(path.read_bytes())
        target = record.get("continuation") if isinstance(record, dict) else None
        if not target:
            return path, record
        if not isinstance(target, str):
            raise ValueError(f"Invalid continuation in {path}")
        path = (path.parent / target).resolve()


def verified_receipt(checkpoint, repo, evidence_root=None):
    if not isinstance(checkpoint, dict) or "resume_receipt" not in checkpoint:
        return None
    spec = checkpoint["resume_receipt"]
    if not isinstance(spec, dict):
        raise ValueError("Expected a resume_receipt object")
    name = spec.get("path")
    pins = checkpoint.get("evidence")
    if not isinstance(name, str) or not isinstance(pins, dict) or name not in pins:
        raise ValueError(f"Resume receipt has no checkpoint digest: {name!r}")
    if evidence_root is None:
        archive = spec.get("archive")
        evidence_root = beneath(repo, archive)
        if not evidence_root.exists() and (repo / ".git").is_file():
            # Linked worktrees normally share the primary checkout's private archive.
            common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=repo))
            if common.name == ".git":
                evidence_root = beneath(common.parent, archive)
    path = beneath(evidence_root, name)
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ValueError(f"Cannot read resume receipt {path}: {error.strerror}") from error
    digest = hashlib.sha256(raw).hexdigest()
    if digest != pins[name]:
        raise ValueError(f"SHA-256 mismatch for {path}: expected {pins[name]}, read {digest}")
    try:
        score = json.loads(raw)
    except ValueError as error:
        raise ValueError(f"Invalid JSON in resume receipt {name}: {error}") from error
    selectors = spec.get("measurements")
    if not isinstance(selectors, dict) or not selectors:
        raise ValueError(f"Missing measurement selectors for {name}")
    values = {}
    for label, keys in selectors.items():
        if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
            raise ValueError(f"Expected JSON field names for {name}: {label}")
        value = score
        for key in keys:
            if not isinstance(value, dict) or key not in value:
                raise ValueError(f"Missing measurement in {name}: {label} ({key})")
            value = value[key]
        if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)):
            raise ValueError(f"Expected a finite measurement in {name}: {label}")
        values[label] = value
    return {"path": name, "sha256": digest, "measurements": values}
