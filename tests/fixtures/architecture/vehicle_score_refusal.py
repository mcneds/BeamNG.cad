"""Independent offline client: recover scored repeats and refuse unsupported qualification.

The package and recordings are synthetic. The vehicle scorer and production job and
receipt owners run unchanged; native recording has a tripwire so this fixture never
starts Drive. --repository permits replaying the same caller against an older tree.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
import uuid
import zipfile
from unittest.mock import patch


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package(root):
    variant = dict(revision="a" * 64, snapshot="b" * 64, deviceId="rear",
                   runtimeDevice="drive_rear", effectiveRatio=-7)
    files = {"vehicles/mochi/" + name: (b"<COLLADA/>" if name.endswith(".dae") else b"{}")
             for name in ("mochi.jbeam", "mochi.dae", "main.materials.json", "info.json", "base.pc", "info_base.json")}
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
    manifest = root / "manifest.json"
    write(manifest, dict(version=1, kind="exported_vehicle", physics_snapshot_version=2, capabilities=["vehicle"],
                         model="mochi", config="base.pc", expected_dry_mass_kg=10, files=hashes, api_variant=variant))
    archive = root / "work/dist/ak1di_mochi.zip"
    archive.parent.mkdir(parents=True)
    with zipfile.ZipFile(archive, "w") as stream:
        for name, raw in files.items():
            stream.writestr(name, raw)
    write(root / "static_frame_build.json", dict(format="truemesh-static-frame-build", version=2,
          status="succeeded", generation_status="succeeded", qualification_status="not_qualified",
          zip_file=archive.relative_to(root).as_posix(), zip_sha256=digest(archive),
          component_files=hashes, component_manifest_sha256=digest(manifest)))
    return manifest, variant


def recording(folder, plan, manifest, attempt):
    from frame_harness.vehicle import analyze
    folder.mkdir(parents=True)
    with (folder / "vehicle.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["t", "speed", "relative_node_speed", "broken", "up_z"])
        for second in range(31):
            writer.writerow([second, 0.3, 0, 0, 1])
    observation = dict(manifest["api_variant"], vehicleId=2)
    spawn = dict(job_id=attempt, session_id="synthetic-session", vehicleId=2, model=manifest["model"])
    completion = dict(status="completed", samples=31, api_observed=observation,
                      job_id=attempt, session_id=spawn["session_id"])
    write(folder / "spawn.json", spawn)
    write(folder / "build_manifest.json", manifest)
    write(folder / "job.json", dict(id=attempt, session_id=spawn["session_id"], scenario=plan["scenario"],
                                    duration=30, model=manifest["model"], config=manifest["config"], manifest=manifest))
    write(folder / "compiled.json", dict(mass_kg=10))
    write(folder / "completion.json", completion)
    write(folder / "session.json", dict(argv=["BeamNG.drive.x64.exe"], session_id=spawn["session_id"]))
    scored = analyze(folder, manifest, plan["scenario"], completion)
    # Older scorers did not serialize this hash. The baseline probe uses the same
    # bytes just analyzed; current production supplies its own read-once hash.
    scored.setdefault("telemetry_sha256", digest(folder / "vehicle.csv"))
    write(folder / "result.json", scored)
    named = {key: scored["checks"][key] for key in plan["scoreLimits"]}
    receipt = dict(version=1, scenario=plan["scenario"], snapshot=plan["snapshot"], requestedRevision=plan["revision"],
                   zipSha256=plan["zipSha256"], spawned=spawn, observed=observation, recordingCompleted=True,
                   recordingStatus=scored["recording_status"], scenarioStatus=scored["status"],
                   qualificationStatus=scored["qualification_status"], checks=scored["checks"], metrics=scored["metrics"],
                   telemetry="vehicle.csv", telemetrySha256=scored["telemetry_sha256"],
                   runtime=dict(executable="BeamNG.drive.x64.exe", mode="rendered", sessionId=spawn["session_id"]),
                   numericalAcceptance=dict(scope="named protocol score limits", status="failed", checks=named))
    return receipt


def exercise(repository, root):
    sys.path.insert(0, str(repository / "beamng.cad/FramePipeline"))
    import harness_jobs as jobs
    import verification_receipts
    from frame_harness.vehicle import SCENARIOS

    manifest_path, variant = package(root / "package")
    manifest = json.loads(manifest_path.read_bytes())
    build = manifest_path.with_name("static_frame_build.json")
    build_before = build.read_bytes()
    store = root / "jobs"
    db = jobs.connect(store)
    # The independent fixture seeds an interrupted dispatch, including on the
    # baseline schema, then uses the normal executor recovery entry point.
    db.execute("""CREATE TABLE IF NOT EXISTS vehicle_attempts (
        job TEXT NOT NULL, number INTEGER NOT NULL, spawn_job TEXT NOT NULL UNIQUE,
        PRIMARY KEY(job, number))""")
    report = {"recording": {}, "refusals": {}, "nativeLaunches": 0}

    def run(name, change=None):
        verified = jobs.VerifiedVehiclePlan(manifest_path.parent, variant["revision"], "settle", 1,
                                             requested_score="scenario")
        plan = verified.as_dict()
        job = jobs.submit_vehicle(db, name, verified, game=root / "unused-game", profile=root / "unused-profile")
        attempt = uuid.uuid4().hex
        with db:
            db.execute("INSERT INTO vehicle_attempts VALUES(?,?,?)", (job, 1, attempt))
        folder = store / job / "repeat-1"
        receipt = recording(folder, plan, manifest, attempt)
        if change:
            change(receipt, folder)
        write(folder / "run-receipt.json", receipt)
        before = {path.name: path.read_bytes() for path in folder.iterdir()}
        with patch.object(jobs, "record", side_effect=AssertionError("Native recording is forbidden in this fixture")) as native:
            state = jobs.execute(db, store, job)
            report["nativeLaunches"] += native.call_count
        unchanged = all(path.read_bytes() == before[path.name] for path in folder.iterdir())
        row = dict(state=state["state"], credited=state["recordedRepeats"], reason=state["reason"], evidenceUnchanged=unchanged)
        if change:
            row["refused"] = state["state"] == "failed" and state["recordedRepeats"] == 0 and unchanged
            report["refusals"][name] = row
        else:
            result = jobs.read_job(store, job, evidence=True)
            row.update(score=result["repeats"][0]["score"],
                       qualification=result["repeats"][0]["receipt"]["qualificationStatus"])
            report["recording"] = row

    try:
        run("completed-failed-score")
        run("failed-recording", lambda row, _: row.update(recordingStatus="failed"))
        run("nonboolean-completion", lambda row, _: row.update(recordingCompleted="false"))
        run("wrong-instance", lambda row, _: row["observed"].update(vehicleId=True))
        run("physical-qualification", lambda row, _: row.update(qualificationStatus="qualified"))
        run("false-numerical-verdict", lambda row, _: row["numericalAcceptance"].update(status="passed"))
        run("wrong-runtime", lambda row, _: row["runtime"].update(mode="no_ui"))

        def coherent_false_score(row, _):
            checks = {name: True for name in row["checks"]}
            row.update(checks=checks, scenarioStatus="passed", qualificationStatus="scenario_verified")
            row["numericalAcceptance"].update(status="passed", checks={name: True for name in row["numericalAcceptance"]["checks"]})
        run("changed-original-score", coherent_false_score)

        def replaced_score(row, folder):
            coherent_false_score(row, folder)
            source = folder / "result.json"
            original = json.loads(source.read_bytes())
            original.update(checks=row["checks"], status="passed", qualification_status="scenario_verified")
            write(source, original)
        run("matched-false-score", replaced_score)

        def different_completion(row, folder):
            source = folder / "completion.json"
            original = json.loads(source.read_bytes())
            original.update(job_id="another-run")
            write(source, original)
        run("changed-completion", different_completion)

        def different_vehicle(row, folder):
            source = folder / "completion.json"
            original = json.loads(source.read_bytes())
            original.update(vehicleId=3)
            write(source, original)
        run("changed-completed-vehicle", different_vehicle)

        def different_spawn(row, folder):
            source = folder / "spawn.json"
            original = json.loads(source.read_bytes())
            original.update(vehicleId=3)
            write(source, original)
        run("changed-spawn", different_spawn)

        def change_job(folder, **updates):
            source = folder / "job.json"
            write(source, dict(json.loads(source.read_bytes()), **updates))

        def changed_manifests(row, folder):
            changed = dict(manifest, expected_dry_mass_kg=100)
            write(folder / "build_manifest.json", changed)
            change_job(folder, manifest=changed)
        run("changed-manifests", changed_manifests)
        run("wrong-job-manifest", lambda _, folder: change_job(folder, manifest={}))
        run("wrong-build-manifest", lambda _, folder: write(folder / "build_manifest.json", {}))
        run("wrong-job-attempt", lambda _, folder: change_job(folder, id="other"))
        run("wrong-job-session", lambda _, folder: change_job(folder, session_id="other"))
        run("wrong-job-scenario", lambda _, folder: change_job(folder, scenario="braking"))
        run("wrong-job-model", lambda _, folder: change_job(folder, model="other"))
        run("wrong-job-config", lambda _, folder: change_job(folder, config="other.pc"))
        run("wrong-job-duration", lambda _, folder: change_job(folder, duration=1))
        run("wrong-job-mode", lambda _, folder: change_job(folder, no_ui=True))

        def truncated_score(row, folder):
            checks = {"capture_saved": True}
            row.update(checks=checks, scenarioStatus="passed", qualificationStatus="scenario_verified")
            row["numericalAcceptance"].update(status="unscored", checks={name: None for name in row["numericalAcceptance"]["checks"]})
            source = folder / "result.json"
            scored = json.loads(source.read_bytes())
            scored.update(checks=checks, status="passed", qualification_status="scenario_verified")
            write(source, scored)
        run("truncated-passing-score", truncated_score)

        def substituted_trace(row, folder):
            trace = folder / "vehicle.csv"
            trace.write_bytes(trace.read_bytes().replace(b"0.3", b"0.0"))
            row["telemetrySha256"] = digest(trace)
        run("changed-scored-trace", substituted_trace)
        run("undispatched-instance", lambda row, _: row["spawned"].update(job_id="different-attempt"))

        suite = root / "unsupported-acceptance"
        runs = [dict(status="passed", recording_status="completed", scenario=name,
                     directory=str(suite / f"{name}-{number}"), api_observed=dict(variant, vehicleId=2),
                     api_spawn=dict(vehicleId=2)) for name in SCENARIOS for number in range(3)]
        evidence = suite / "acceptance.json"
        write(evidence, dict(status="passed", recording_status="completed", verifier_unchanged=True,
                             manifest_sha256=digest(manifest_path), required_runs=len(runs), completed_runs=len(runs), runs=runs))
        try:
            verification_receipts.record_vehicle_check(manifest_path, evidence, "acceptance")
        except ValueError as error:
            report["unsupportedAcceptance"] = dict(refused=True, reason=str(error))
        else:
            report["unsupportedAcceptance"] = dict(refused=False)
        report["buildUnchanged"] = build.read_bytes() == build_before
        report["passed"] = (report["recording"]["state"] == "completed" and report["recording"]["credited"] == 1
                            and report["recording"]["score"] == "failed" and report["recording"]["qualification"] == "not_qualified"
                            and all(row["refused"] for row in report["refusals"].values())
                            and report["unsupportedAcceptance"]["refused"] and report["buildUnchanged"]
                            and report["nativeLaunches"] == 0)
        return report
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repository", type=Path, default=Path(__file__).resolve().parents[3])
    args = parser.parse_args()
    outcome = exercise(args.repository.resolve(), args.output.resolve())
    print(json.dumps(outcome, indent=2))
    raise SystemExit(0 if outcome["passed"] else 1)
