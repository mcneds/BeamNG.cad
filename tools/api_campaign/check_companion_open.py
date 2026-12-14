"""Reconcile both opening routes against the latest saved working project and its recorded predecessor."""
import argparse
import hashlib
import json
from pathlib import Path


def unique_fields(pairs):
    fields = {}
    for name, value in pairs:
        if name in fields:
            raise ValueError(f"Duplicate companion evidence field {name!r}. Regenerate the observation.")
        fields[name] = value
    return fields


def resolved_configuration(value):
    return isinstance(value, str) and value.strip() not in ("", "??Config??")


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_fields)


def pin(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def completed_revision(path):
    revision = read(path)
    if (revision.get("Format") != "beamng-association-assembly" or revision.get("Status") != "completed"
            or type(revision.get("Version")) is not int or not 1 <= revision["Version"] <= 5):
        raise ValueError(f"Expected a completed supported companion receipt at {path}")
    return revision


def check(source_button, previous_button, api):
    if len({source_button.name, previous_button.name, api.name}) != 3:
        raise ValueError("Use three distinct run folder names so every receipt keeps its own digest.")
    fixture = read(api / "fixture.json")
    receipt = Path(fixture["receipt"])
    current = completed_revision(receipt)
    history = Path(current["Assembly"]).parent / "previous-working-assembly.json"
    previous = completed_revision(history)
    source = Path(fixture["source"])
    earlier = Path(fixture["earlier"])
    target = Path(current["Project"])
    saved = read(target)
    profile = Path(str(target) + ".profile.json")
    settings = read(profile)
    assembly = Path(saved["SourceDocument"])
    if (earlier != Path(previous["Project"]) or previous["Assembly"] != current["PreviousAssembly"]
            or Path(current["SourceProject"]) != source or current["Assembly"] != saved["SourceDocument"]
            or current["SourceDocument"] != read(source)["SourceDocument"]
            or previous["SourceDocument"] != current["SourceDocument"] or previous["Assembly"] != read(earlier)["SourceDocument"]
            or previous["SourceProject"] != current["SourceProject"] or target != Path(fixture["target"])):
        raise ValueError("Archived current and previous revisions disagree")
    inputs = {path: pin(path) for path in (source, earlier, target, receipt, history, profile, assembly)}
    for project in (source, earlier, target):
        path = Path(str(project) + ".companion.json")
        link = read(path)
        if (link.get("Format") != "beamng-companion-link" or Path(link["Receipt"]) != receipt
                or Path(link.get("SourceProject", source)) != source):
            raise ValueError(f"Companion link does not identify the selected family at {path}")
        inputs[path] = pin(path)
    build = runtime = None
    observations = {}
    for mode, run, roles in (("source-button", source_button, ["source"]), ("previous-button", previous_button, ["previous"]),
                             ("api", api, ["source", "previous"])):
        data = read(run / "opened-companion.json")
        dll = Path((run / "branch-bin.txt").read_text(encoding="utf-8-sig").strip()) / "beamng.cad.dll"
        reported = data.get("inputs")
        if (len(inputs) != 10 or type(data.get("preserved")) is not int or data["preserved"] != len(inputs)
                or not isinstance(reported, dict) or len(reported) != len(inputs)
                or {Path(path): value for path, value in reported.items()} != inputs):
            raise ValueError(f"{mode}: saved inputs differ from the relocated fixture")
        for field in ("results", "native", "configurations"):
            if not isinstance(data.get(field), dict) or set(data[field]) != set(roles):
                raise ValueError(f"{mode}: expected {field} roles {roles}, rerun this caller")
        expected_guards = ["stale_receipt", "unrelated_link"] if mode == "api" else []
        guards = data.get("guards")
        if (not isinstance(guards, list) or len(guards) != len(expected_guards)
                or any(required not in guards for required in expected_guards)):
            raise ValueError(f"{mode}: invalid rejection evidence, expected {expected_guards}")
        if (read(run / "fixture.json") != fixture or data["archiveSha256"] != fixture["archiveSha256"]
                or data["mode"] != mode or not isinstance(data.get("runtime"), str) or not data["runtime"].strip()
                or data["addInSha256"] != pin(dll) or (build and build != data["addInSha256"])
                or (runtime and runtime != data["runtime"])):
            raise ValueError(f"{mode}: unexpected caller, runtime or fixture")
        build, runtime = data["addInSha256"], data["runtime"]
        observations[mode] = {}
        for role in roles:
            row = data["results"][role]
            project = Path(fixture["source" if role == "source" else "earlier"])
            working = row.get("WorkingProject") if isinstance(row, dict) else None
            if any(not isinstance(record, dict) or type(record.get("Version")) is not int or record["Version"] != 1
                   for record in (row, working)):
                raise ValueError(f"{mode}/{role}: expected version 1 for both opening receipts")
            if (row["Operation"] != "companion.openLinked" or row["Association"] != role
                    or Path(row["RequestProject"]) != project or row["RequestProjectSha256"] != pin(project)
                    or Path(row["ReceiptPath"]) != receipt or row["ReceiptSha256"] != pin(receipt)
                    or row["SourceProject"] != current["SourceProject"] or row["SourceDocument"] != current["SourceDocument"]
                    or row["ActiveAssembly"] != data["native"][role] or row["ActiveAssembly"] != saved["SourceDocument"]
                    or not resolved_configuration(row.get("ActiveConfiguration"))
                    or row["ActiveConfiguration"] != data["configurations"][role]
                    or working["Operation"] != "project.openSaved" or working["Selection"] != "explicit"
                    or working["VehicleNamespace"] != saved["Identity"]["namespace"]
                    or working["SourceDocument"] != saved["SourceDocument"] or working["ProfileSource"] != "saved"
                    or Path(working["ProfilePath"]) != profile or working["ProfileName"] != settings.get("Name")
                    or working["ProfileConfiguration"] != settings.get("Configuration")
                    or Path(working["ProjectPath"]) != target or working["ProjectId"] != saved["Identity"]["id"]
                    or working["ProjectSha256"] != pin(target) or working["ProfileSha256"] != pin(profile)):
                raise ValueError(f"{mode}/{role}: activated CAD, saved project or profile differs from the fixture")
            observations[mode][role] = dict(input=pin(project), association=role, working=pin(target),
                                            identity=working["ProjectId"], profile=working["ProfileSha256"],
                                            assembly=inputs[assembly], configuration=row["ActiveConfiguration"])
    for role, mode in (("source", "source-button"), ("previous", "previous-button")):
        if observations[mode][role] != observations["api"][role]:
            raise ValueError(f"{role}: workspace and API diverged")
    if observations["api"]["source"]["configuration"] != observations["api"]["previous"]["configuration"]:
        raise ValueError("Source and previous links activated different configurations")
    return dict(version=1, operation="companion.openLinked", archive=fixture["archiveSha256"], current=pin(receipt),
                runtime=runtime, addInSha256=build, observations=observations, guards=data["guards"],
                receipts={run.name:pin(run/"opened-companion.json") for run in (source_button, previous_button, api)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source_button", "previous_button", "api", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(check(args.source_button, args.previous_button, args.api), indent=2)+"\n", encoding="utf-8")
