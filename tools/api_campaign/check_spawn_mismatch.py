"""Check that archive spawn rejects a stale controller in a same-model package."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

PIPELINE = Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline"
sys.path.insert(0, str(PIPELINE))
from build_static_frame import completed_build, digest
from verification_receipts import check_archive_spawn


def check(staged, requested, game, output):
    record, archive = completed_build(staged / "static_frame_build.json")
    completed_build(requested / "static_frame_build.json")
    manifest = json.loads((staged / "manifest.json").read_bytes())
    other = json.loads((requested / "manifest.json").read_bytes())
    actual = manifest["api_variant"]["revision"]
    expected = other["api_variant"]["revision"]
    if actual == expected or manifest["model"] != other["model"]:
        raise ValueError("This fixture needs two distinct revisions of the same model")
    output.mkdir(parents=True, exist_ok=False)
    # Copy only the metadata being intentionally changed. The original controller
    # stays in the unchanged ZIP, and both inputs retain their original receipts.
    with tempfile.TemporaryDirectory(dir=output, prefix="fixture-") as directory:
        fixture = Path(directory)
        for name in [record["zip_file"], *record["component_provenance_sha256"]]:
            destination = fixture / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.link(staged / name, destination)
        manifest["api_variant"]["revision"] = expected
        manifest_path = fixture / "manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        record["component_manifest_sha256"] = digest(manifest_path)
        (fixture / "static_frame_build.json").write_text(json.dumps(record), encoding="utf-8")
        pin = json.loads((staged / "capture-build.json").read_bytes())
        pin["revision"] = expected
        (fixture / "capture-build.json").write_text(json.dumps(pin), encoding="utf-8")
        evidence, path = check_archive_spawn(manifest_path, game, archive_sha256=record["zip_sha256"],
                                             manifest_sha256=record["component_manifest_sha256"], store=output)
    observed = evidence["completion"].get("api_observed") or {}
    if (evidence["status"] != "failed" or evidence["identityMatched"] or observed.get("revision") != actual
            or evidence["requestedRevision"] != expected or observed["effectiveRatio"] != manifest["api_variant"]["effectiveRatio"]
            or not any("wrong_instance" in issue for issue in evidence["archive_issues"])):
        raise ValueError("Wrong-revision check did not reproduce the requested failure: " + str(path))
    print(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("staged", "requested", "game", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    check(**vars(parser.parse_args()))
