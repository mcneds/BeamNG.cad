"""Reconcile both opening routes against the latest saved working project and its recorded predecessor."""
import argparse
import hashlib
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def pin(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(source_button, previous_button, api):
    fixture = read(api / "fixture.json")
    receipt = Path(fixture["receipt"])
    current = read(receipt)
    previous = read(Path(current["Assembly"]).parent / "previous-working-assembly.json")
    target = Path(current["Project"])
    saved = read(target)
    if (Path(fixture["earlier"]) != Path(previous["Project"]) or previous["Assembly"] != current["PreviousAssembly"]
            or previous["SourceProject"] != current["SourceProject"] or target != Path(fixture["target"])):
        raise ValueError("Archived current and previous revisions disagree")
    build = runtime = None
    observations = {}
    for mode, run, roles in (("source-button", source_button, ["source"]), ("previous-button", previous_button, ["previous"]),
                             ("api", api, ["source", "previous"])):
        data = read(run / "opened-companion.json")
        dll = Path((run / "branch-bin.txt").read_text(encoding="utf-8-sig").strip()) / "beamng.cad.dll"
        if (read(run / "fixture.json") != fixture or data["archiveSha256"] != fixture["archiveSha256"]
                or data["mode"] != mode or set(data["results"]) != set(roles) or data["preserved"] < 7
                or data["addInSha256"] != pin(dll) or (build and build != data["addInSha256"])
                or (runtime and runtime != data["runtime"])):
            raise ValueError(f"{mode}: unexpected caller, runtime or fixture")
        build, runtime = data["addInSha256"], data["runtime"]
        observations[mode] = {}
        for role in roles:
            row = data["results"][role]
            project = Path(fixture["source" if role == "source" else "earlier"])
            working = row["WorkingProject"]
            if (row["Operation"] != "companion.openLinked" or row["Version"] != 1 or row["Association"] != role
                    or Path(row["RequestProject"]) != project or row["RequestProjectSha256"] != pin(project)
                    or Path(row["ReceiptPath"]) != receipt or row["ReceiptSha256"] != pin(receipt)
                    or row["SourceProject"] != current["SourceProject"] or row["SourceDocument"] != current["SourceDocument"]
                    or row["ActiveAssembly"] != data["native"][role] or row["ActiveAssembly"] != saved["SourceDocument"]
                    or Path(working["ProjectPath"]) != target or working["ProjectId"] != saved["Identity"]["id"]
                    or working["ProjectSha256"] != pin(target) or working["ProfileSha256"] != pin(Path(str(target)+".profile.json"))):
                raise ValueError(f"{mode}/{role}: activated CAD, saved project or profile differs from the fixture")
            observations[mode][role] = dict(input=pin(project), association=role, working=pin(target),
                                            identity=working["ProjectId"], profile=working["ProfileSha256"],
                                            assembly=pin(Path(row["ActiveAssembly"])), configuration=row["ActiveConfiguration"])
        if mode == "api" and set(data["guards"]) != {"stale_receipt", "unrelated_link"}:
            raise ValueError("Missing rejection with preserved activation, selection and saved files")
    for role, mode in (("source", "source-button"), ("previous", "previous-button")):
        if observations[mode][role] != observations["api"][role]:
            raise ValueError(f"{role}: workspace and API diverged")
    return dict(version=1, operation="companion.openLinked", archive=fixture["archiveSha256"], current=pin(receipt),
                runtime=runtime, addInSha256=build, observations=observations, guards=data["guards"],
                receipts={run.name:pin(run/"opened-companion.json") for run in (source_button, previous_button, api)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source_button", "previous_button", "api", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(check(args.source_button, args.previous_button, args.api), indent=2)+"\n", encoding="utf-8")
