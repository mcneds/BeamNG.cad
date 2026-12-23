"""Build a diagnostic copy of a generated vehicle with selected nodes braced to its frame."""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import numpy as np


def build_trial(source, run_dir, part, targets, anchors, spring, damp):
    if not math.isfinite(spring) or spring <= 0 or not math.isfinite(damp) or damp < 0:
        raise ValueError("Use a positive finite spring rate and nonnegative finite damping.")
    if len(set(targets + anchors)) != len(targets + anchors):
        raise ValueError("Targets and anchors must be distinct node IDs.")
    if len(anchors) < 3:
        raise ValueError("Choose at least three frame anchors.")

    output = run_dir / "rigidify-diagnostic.zip"
    with ZipFile(source) as vehicle:
        matches = []
        for info in vehicle.infolist():
            if Path(info.filename).name == part + ".jbeam":
                contents = json.loads(vehicle.read(info))
                if part in contents:
                    matches.append((info, contents))
        if len(matches) != 1:
            raise ValueError(f"Expected one generated {part}.jbeam containing part {part}.")
        member, contents = matches[0]
        body = contents[part]
        nodes = body["nodes"]
        xyz = [nodes[0].index(key) for key in ("posX", "posY", "posZ")]
        node_id = nodes[0].index("id")
        ids = set(targets + anchors)
        positions = {}
        for row in nodes[1:]:
            if isinstance(row, dict):
                if any(key in row for key in ("nodeOffset", "nodeMove", "nodeRotate", "nodeScale")):
                    raise ValueError("Use expanded node coordinates for this diagnostic.")
                continue
            if row[node_id] in ids:
                if row[node_id] in positions:
                    raise ValueError(f"Duplicate node {row[node_id]}.")
                positions[row[node_id]] = np.array([row[col] for col in xyz], dtype=float)
        if ids != positions.keys():
            raise ValueError(f"Missing nodes in {part}: {sorted(ids - positions.keys())}")

        beams = body["beams"]
        if beams[0][:2] != ["id1:", "id2:"]:
            raise ValueError("Expected the generated beam endpoint columns.")
        existing = {frozenset(row[:2]) for row in beams[1:] if isinstance(row, list)}
        properties = dict(beamType="|NORMAL", beamSpring=spring, beamDamp=damp,
                          beamPrecompression=1, beamDeform=1e30, beamStrength=1e30,
                          breakGroup="")
        additions = []
        stiffness = {}
        for target in targets:
            axes = []
            for anchor in anchors:
                if frozenset((target, anchor)) in existing:
                    raise ValueError(f"{target} and {anchor} already share a beam. Choose another anchor.")
                delta = positions[anchor] - positions[target]
                length = np.linalg.norm(delta)
                if not math.isfinite(length) or length == 0:
                    raise ValueError(f"Invalid brace length for {target} to {anchor}.")
                axes.append(delta / length)
                additions.append([target, anchor, properties])
            axes = np.array(axes)
            if np.linalg.matrix_rank(axes) < 3:
                raise ValueError(f"Brace directions at {target} do not span three translations.")
            # Axial springs in parallel at the target, assuming fixed frame anchors.
            stiffness[target] = np.linalg.eigvalsh(spring * (axes.T @ axes)).tolist()

        # Insert before any subsequent beam-option rows to avoid inherited part settings.
        beams[1:1] = additions
        replacement = json.dumps(contents, separators=(",", ":"), allow_nan=False).encode()
        run_dir.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as handle:
            try:
                with ZipFile(handle, "w") as trial:
                    trial.comment = vehicle.comment
                    for info in vehicle.infolist():
                        trial.writestr(info, replacement if info is member else vehicle.read(info))
            except BaseException:
                handle.close()
                output.unlink()
                raise

    def digest(path):
        with path.open("rb") as stream:
            checksum = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
            return checksum.hexdigest()

    return dict(scope="Diagnostic only", source=str(source), source_sha256=digest(source),
                trial=str(output), trial_sha256=digest(output), part=part, targets=targets,
                anchors=anchors, brace_count=len(additions), spring_N_m=spring, damp_Ns_m=damp,
                principal_stiffness_fixed_anchors_N_m=stiffness)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--part", required=True, help="Generated part ID matching its JBeam filename")
    parser.add_argument("--targets", nargs="+", required=True)
    parser.add_argument("--anchors", nargs="+", required=True)
    parser.add_argument("--spring", type=float, required=True)
    parser.add_argument("--damp", type=float, required=True)
    args = parser.parse_args()
    try:
        result = build_trial(args.source, args.run_dir, args.part, args.targets, args.anchors,
                             args.spring, args.damp)
    except (BadZipFile, ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    json.dump(result, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
