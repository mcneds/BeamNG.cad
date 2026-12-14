"""Evaluate the archived machine results used in the API campaign dashboard."""
import hashlib
import json
import math
import re

if __package__:
    from .check_companion_open import resolved_configuration, unique_fields
else:
    from check_companion_open import resolved_configuration, unique_fields


def same_fields(actual, expected, fields):
    return all(actual[field] == expected[field] for field in fields)


def positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def portable(evidence, receipt):
    required = {"relocation", "pinned identity", "unsupported version", "path escape", "changed bytes",
                "failed publication", "missing input", "existing project load without rewrite"}
    return (receipt["fixture"] == evidence["fixture"] == "capture-v1"
            and digest(receipt["snapshot"]) and receipt["snapshot"] == evidence["snapshot"]
            and receipt["artifacts"] == evidence["verifiedArtifacts"] == 3
            and set(receipt["readers"]) == {"add-in DLL", "Python CLI"}
            and required <= set(receipt["passed"]) and set(evidence["checks"]) <= set(receipt["passed"]))


def identity(evidence, receipt):
    records = receipt["recordings"]
    if len(records) != 2 or len(evidence["recordings"]) != 2:
        return False
    for run, row in zip(records, evidence["recordings"]):
        observed, spawn = run["observed"], run["spawned"]
        if not (run["recordingCompleted"] is True and observed == row["observed"] and spawn == row["spawned"]
                and digest(run["requestedRevision"]) and run["requestedRevision"] == row["revision"] == observed["revision"]
                and positive(observed["vehicleId"]) and observed["vehicleId"] == spawn["vehicleId"]
                and spawn["model"] == row["model"] and spawn["job_id"] and spawn["session_id"]
                and run["snapshot"] == row["snapshot"] and digest(row["telemetrySha256"])
                and run["telemetrySha256"] == row["telemetrySha256"]):
            return False
    a, b = records
    negative, completion, summary = receipt["mismatch"], receipt["completion"], evidence["mismatch"]
    return (a["requestedRevision"] != b["requestedRevision"] and a["snapshot"] == b["snapshot"]
            and a["spawned"]["model"] == b["spawned"]["model"] == negative["spawned"]["model"]
            and a["observed"]["effectiveRatio"] != b["observed"]["effectiveRatio"]
            and negative["rejected"] is True and same_fields(negative, summary, ("stagedRevision", "requestedRevision", "observed", "spawned"))
            and digest(negative["requestedRevision"]) and negative["requestedRevision"] != negative["stagedRevision"]
            and negative["observed"]["revision"] == negative["stagedRevision"]
            and any(same_fields(negative["observed"], run["observed"], ("revision", "deviceId", "runtimeDevice", "effectiveRatio")) for run in records)
            and negative["observed"]["vehicleId"] == negative["spawned"]["vehicleId"]
            and same_fields(negative["spawned"], completion, ("job_id", "session_id"))
            and negative["observed"] == completion["api_observed"] and completion["status"] == summary["status"] == "failed"
            and completion["samples"] == summary["samples"] == 0
            and completion["reason"] == summary["reason"] == "Loaded vehicle revision or effective ratio differs from request")


def sweep(evidence, receipt):
    rows = receipt["recordings"]
    if len(rows) != 3 or len(evidence["recordings"]) != 3:
        return False
    for row, summary in zip(rows, evidence["recordings"]):
        if not (same_fields(row, summary, row.keys() - {"packageRun", "recordingRun"})
                and summary["recordingCompleted"] is True and positive(row["requestedRatio"])
                and row["compiledRatio"] == row["observedRatio"]
                and all(digest(row[k]) for k in ("revision", "telemetrySha256", "zipSha256"))
                and row["samples"] >= 10 and positive(row["vehicleId"]) and positive(row["lastSampleSeconds"])):
            return False
    return (same_fields(receipt, evidence, ("snapshot", "frameReceiptSha256"))
            and all(digest(receipt[k]) for k in ("snapshot", "frameReceiptSha256"))
            and all(len({row[k] for row in rows}) == 3 for k in ("revision", "job", "requestedRatio"))
            and all(len({row[k] for row in rows}) == 1 for k in ("model", "scenario", "deviceId")))


def matches_builds(root, gate, receipt):
    for row in receipt["recordings"]:
        revision = row.get("requestedRevision") if gate["id"] == "runtime-identity" else row["revision"]
        if not digest(revision):
            return False
        raw = (root / "receipts" / "builds" / (revision + ".json")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != gate["buildReceipts"][revision]:
            return False
        build = json.loads(raw)
        if (build["revision"] != revision or build["zipSha256"] != row["zipSha256"]
                or not positive(build["requestedRatio"]) or abs(build["effectiveRatio"]) != build["requestedRatio"]):
            return False
        if gate["id"] == "runtime-identity":
            if (build["snapshot"] != row["snapshot"]
                    or not same_fields(build, row["observed"], ("deviceId", "runtimeDevice", "effectiveRatio"))):
                return False
        elif (build["snapshot"] != receipt["snapshot"] or build["effectiveRatio"] != row["compiledRatio"]
              or not same_fields(build, row, ("deviceId", "requestedRatio"))
              # Older sweep receipts used one name for the reviewed reduction.
              or row.get("runtimeDevice", row["deviceId"]) != build["runtimeDevice"]):
            return False
    return True


def game_variant(evidence, receipt):
    parent, other, child = (receipt[name] for name in ("parentBuild", "otherBuild", "childBuild"))
    before, preview, after = (receipt["observations"][name] for name in ("parent", "preview", "child"))
    return (len({parent["revision"], other["revision"], child["revision"]}) == 3
            and all(digest(build["revision"]) and digest(build["zipSha256"]) for build in (parent, other, child))
            and parent["snapshot"] == other["snapshot"] == child["snapshot"] and digest(parent["snapshot"])
            and child["parentRevision"] == before["revision"] == preview["revision"] == parent["revision"]
            and evidence["parent"] == before["revision"] and evidence["child"] == after["revision"] == child["revision"]
            and same_fields(before, parent, ("effectiveRatio","deviceId","runtimeDevice"))
            and same_fields(after, child, ("effectiveRatio","deviceId","runtimeDevice"))
            and same_fields(preview, before, ("deviceId","runtimeDevice","vehicleId"))
            and positive(before["vehicleId"]) and positive(after["vehicleId"])
            and preview["effectiveRatio"] == after["effectiveRatio"] != before["effectiveRatio"]
            and positive(child["requestedRatio"]) and abs(after["effectiveRatio"]) == child["requestedRatio"])


def expanded_operations(evidence, receipt):
    points = receipt["points"]
    switch = receipt["documentSwitch"]
    scene = receipt["scene"]
    fixtures = receipt["fixtures"]
    reduction = receipt["reduction"]
    reserve = receipt["reserve"]
    return (
        digest(receipt["sweepJob"]) and receipt["sweepJob"] == receipt["mcpJob"]
        and [row["requestedRatio"] for row in points] == [7, 8, 9]
        and len({row["requestedRevision"] for row in points}) == 3
        and all(row["recordingCompleted"] and row["mode"] == "no_ui" and row["samples"] > 0
                and digest(row["telemetrySha256"]) and digest(row["requestedRevision"])
                and row["requestedRevision"] == row["observedRevision"]
                and row["observedRatio"] == row["compiledRatio"]
                and abs(row["compiledRatio"]) == row["requestedRatio"]
                and row["numericalStatus"] == "failed" and row["qualification"] == "not_qualified" for row in points)
        and switch["state"] == "completed" and switch["observedRevision"] == switch["requestedRevision"] == points[0]["requestedRevision"]
        and len(receipt["body"]["bodies"]) == 1 and len(receipt["component"]["bodies"]) == 2
        and set(receipt["body"]["bodies"]) < set(receipt["component"]["bodies"])
        and scene["requested"] == scene["actual"] and scene["actual"] == {
            "runtime":"BeamNG.tech", "physicsHz":4000, "noGPU":True, "noUI":True, "nativeAPI":True}
        and len(set(scene["vehicleSessions"])) == 2 and scene["qualification"] == "not_qualified"
        and receipt["driveScene"]["vehicles"] == 2 and receipt["driveScene"]["primitives"] == 1
        and {f["protocol"] for f in fixtures} == {"frame.spring/v1","frame.flex/v1","frame.torsion/v1"}
        and all(f["recordingCompleted"] and f["screenPassed"] and digest(f["sha256"]) for f in fixtures)
        and reduction == {"channels":34,"maxDelta":0,"qualityMatched":True}
        and reserve["gate"] == "native_pairwise" and reserve["status"] == "failed"
        and reserve["minimum_pairwise_peak"] > reserve["threshold"]
        and receipt["mismatchCredit"] == 0 and all(digest(s["sha256"]) for s in receipt["sources"].values()))


def mount_capture(evidence, receipt):
    api = receipt["apiReceipt"]
    ui_ids, api_ids = receipt["uiAnchorIds"], receipt["apiAnchorIds"]
    return (receipt["version"] == api["Version"] == 1 and receipt["button"] == "capture"
            and api["Operation"] == receipt["operation"] == "component.captureMountPoints"
            and len(set(ui_ids)) == len(ui_ids) == len(set(api_ids)) == len(api_ids) == 4
            and api["AnchorIds"] == api_ids and api["ComponentId"] == receipt["component"]
            and api["Configuration"] == receipt["configuration"]
            and digest(receipt["fixtureSha256"]) and api["InputProjectSha256"] == receipt["fixtureSha256"]
            and digest(receipt["uiFactsSha256"]) and receipt["uiFactsSha256"] == receipt["apiFactsSha256"]
            and digest(receipt["selectionSha256"]) and digest(receipt["rawSha256"])
            and receipt["wrongDocument"] is True and receipt["wrongConfiguration"] is True)


def archive_spawn(evidence, receipt):
    cli, ui, mismatch = (receipt[name] for name in ("cli", "solidworks", "mismatch"))
    fields = ("archive_sha256", "manifest_sha256", "requestedRevision")
    for run in (cli, ui, mismatch):
        observed = run["completion"]["api_observed"]
        if not (run["operation"] == "package.checkSpawn" and run["runtime"] == "BeamNG.drive"
                and run["profileDisposed"] is True and digest(run["receiptSha256"])
                and all(digest(run[key]) for key in fields)
                and run["completion"]["vehicleId"] == observed["vehicleId"]
                and run["sessionId"] == run["completion"]["session_id"]
                and run["jobId"] == run["completion"]["job_id"]
                and run["recordingStatus"] == run["numericalAcceptance"] == "not_requested"
                and run["qualificationStatus"] == "not_qualified"):
            return False
    return (same_fields(cli, ui, fields)
            and all(run["status"] == "passed" and run["identityMatched"] is True
                    and run["completion"]["api_observed"]["revision"] == run["requestedRevision"] for run in (cli, ui))
            and same_fields(cli["completion"]["api_observed"], ui["completion"]["api_observed"],
                            ("deviceId", "runtimeDevice", "effectiveRatio"))
            and len({run["sessionId"] for run in (cli, ui, mismatch)}) == 3
            and len({run["jobId"] for run in (cli, ui, mismatch)}) == 3
            and mismatch["status"] == "failed" and mismatch["identityMatched"] is False
            and mismatch["archive_sha256"] == cli["archive_sha256"]
            and mismatch["requestedRevision"] != cli["requestedRevision"]
            and same_fields(cli["completion"]["api_observed"], mismatch["completion"]["api_observed"],
                            ("revision", "deviceId", "runtimeDevice", "effectiveRatio"))
            and any("wrong_instance" in issue for issue in mismatch["archive_issues"])
            and digest(receipt["buildReceiptBefore"]) and receipt["buildReceiptBefore"] == receipt["buildReceiptAfter"])


def scenario_suite_parity(evidence, receipt):
    cli, ui = receipt["cli"], receipt["solidworks"]
    if not same_fields(cli, ui, ("zipSha256", "manifestSha256", "requestedRevision", "protocol", "scenarios", "model")):
        return False
    if not all(digest(cli[k]) for k in ("zipSha256", "manifestSha256", "requestedRevision")):
        return False
    jobs, sessions = set(), set()
    for case in (cli, ui):
        if not (case["operation"] == "package.checkScenarios" and case["runtime"] == "BeamNG.drive"
                and case["mode"] == "rendered" and case["repeats"] == 3 and case["requiredRuns"] == 24
                and case["scenarioVerdict"] == "failed" and case["numericalAcceptance"] == "failed"
                and case["suiteRecording"] == "incomplete" and case["recordingStatus"] == "completed"
                and case["physicalQualification"] == "not_qualified" and case["attemptedRuns"] == 1
                and case["replayMatched"] is True and case["profileDisposed"] is True
                and all(digest(case[k]) for k in ("rawSha256", "traceSha256", "protocolReceiptSha256"))):
            return False
        observed, spawn = case["observed"], case["spawned"]
        if not (case["scenario"] == "settle" and case["scenarios"][0] == "settle"
                and observed["revision"] == case["requestedRevision"] and observed["deviceId"] == "rearReduction"
                and observed["effectiveRatio"] == 7 and case["jobId"] == spawn["job_id"]
                and case["sessionId"] == spawn["session_id"] and spawn["model"] == case["model"]
                and observed["vehicleId"] == spawn["vehicleId"] and positive(observed["vehicleId"])
                and case["checks"]["low_drift"] is False
                and case["driftLimit"] == {"channel":"speed", "unit":"m/s", "below":0.25}
                and case["tailPeakSpeed"] >= case["driftLimit"]["below"]):
            return False
        jobs.add(case["jobId"])
        sessions.add(case["sessionId"])
    actual_differences = sorted(k for k in cli["checks"] if cli["checks"][k] != ui["checks"].get(k))
    if (cli["checks"].keys() != ui["checks"].keys() or actual_differences != receipt["differentLiveChecks"]
            or actual_differences != ["settled"] or not all(case["checks"]["settled"] == (case["settledSpeed"] < 0.15)
                                                         for case in (cli, ui))):
        return False
    interrupted = receipt["liveCancellation"]
    if not (interrupted["status"] == interrupted["attempt"] == "cancelled" and interrupted["score"] == "unscored"
            and interrupted["session"] not in sessions and interrupted["profileDisposed"] is True
            and digest(interrupted["receiptSha256"]) and digest(interrupted["indexAfter"])
            and interrupted["indexAfter"] == interrupted["indexBefore"]):
        return False
    negative = receipt["negative"]
    return (len(jobs) == len(sessions) == 2 and same_fields(cli["observed"], ui["observed"], ("revision","deviceId","runtimeDevice","effectiveRatio"))
            and negative["stagedStale"] is False and negative["stale"][0].startswith("wrong_archive:")
            and negative["stale"][1].startswith("wrong_manifest:") and negative["cancelled"] == "cancelled"
            and negative["cancelAttempts"] == 0 and digest(negative["cancelSha256"])
            and digest(receipt["buildAfter"]) and receipt["buildAfter"] == negative["buildBefore"] == negative["buildAfter"])


def attachment_parity(evidence, receipt):
    cli, ui = receipt["cli"], receipt["solidworks"]
    scenarios = ("component_settle", "component_load", "mount_release", "mount_load_release") * 3
    pinned = ("projectSha256", "zipSha256", "manifestSha256", "model", "mountCount", "verifier")
    if not same_fields(cli, ui, pinned) or cli["jobId"] == ui["jobId"]:
        return False
    for run in (cli, ui):
        if not (run["operation"] == "package.checkAttachments" and run["runtime"] == "BeamNG.drive"
                and run["protocol"] == "package.attachments/v1" and run["mountCount"] > 0
                and all(digest(run[key]) for key in ("projectSha256", "zipSha256", "manifestSha256", "rawReceiptSha256"))
                and run["recordingStatus"] == "completed" and run["numericalAcceptance"] == "passed"
                and run["protocolQualification"] == "mounting_verified" and run["physicalQualification"] == "not_qualified"
                and run["profileDisposed"] is True and run["replayMatched"] is True
                and tuple(r["scenario"] for r in run["attempts"]) == scenarios and run["repeats"] == 3):
            return False
    seen = set()
    for left, right in zip(cli["attempts"], ui["attempts"]):
        if not same_fields(left, right, ("checks", "metricUnits", "limits")) or left["sessionId"] == right["sessionId"]:
            return False
        for row in (left, right):
            spawn = row["spawned"]
            if not (row["jobId"] not in seen and row["jobId"] == spawn["job_id"] and row["sessionId"] == spawn["session_id"]
                    and row["vehicleId"] == spawn["vehicleId"] and positive(row["vehicleId"]) and spawn["model"] == cli["model"]
                    and row["recordingStatus"] == "completed" and row["numericalAcceptance"] == "passed"
                    and all(value is True for value in row["checks"].values()) and row["checks"]["compiled_nodes"]
                    and all(digest(row["files"][key]) for key in ("component.csv", "spawn.json", "release.png", "completion.json"))
                    and row["metricUnits"]["maximum_relative_speed"] == "m/s"):
                return False
            seen.add(row["jobId"])
            if row["scenario"] == "mount_release" and not (row["checks"]["all_breakable_mounts_release"]
                    and row["checks"]["every_detached_part_moves"] and row["metrics"]["detachable_components"]):
                return False
            if row["scenario"] == "mount_load_release" and not (row["checks"]["force_induced_failure"]
                    and positive(row["metrics"]["first_recorded_failure_force_n"])
                    and row["metricUnits"]["first_recorded_failure_force_n"] == "N"):
                return False
    negative = receipt["stale"]
    return (negative["error"].startswith("stale_project:") and negative["staged"] is False
            and negative["error"] in negative["solidworksMessage"] and negative["solidworksStaged"] is False
            and digest(negative["modifiedSha256"]) and negative["modifiedSha256"] != cli["projectSha256"]
            and digest(negative["buildBefore"]) and negative["buildBefore"] == negative["buildAfter"] == receipt["buildAfter"])


def build_vehicle_calibration(evidence, receipt):
    select, clear = receipt["selected"], receipt["cleared"]
    return (select["Version"] == clear["Version"] == 1
            and select["Operation"] == "project.selectVehicleCalibration" and clear["Operation"] == "project.clearVehicleCalibration"
            and select["ProjectId"] == clear["ProjectId"] and bool(select["ProjectId"])
            and digest(select["InputProjectSha256"]) and digest(clear["ResultProjectSha256"])
            and digest(select["ResultProjectSha256"]) and select["InputProjectSha256"] != select["ResultProjectSha256"]
            and select["ResultProjectSha256"] == clear["InputProjectSha256"] == receipt["uiSelectedHash"]
            and clear["ResultProjectSha256"] == receipt["uiClearedHash"] != receipt["uiSelectedHash"]
            and digest(select["Sha256"]) and select["Sha256"] == receipt["sidecarSha256"] and select["File"].endswith(select["Sha256"]+".json")
            and clear["File"] is None and clear["Sha256"] is None and clear["Name"] is None
            and all(receipt[key] is True for key in ("rejectedStaleProject","rejectedChangedRecord","invalidRejected","cancelled","reviewDisposed")))


def tagged_cad_parity(evidence, receipt):
    api, ui = receipt["api"], receipt["solidworks"]
    expected = ("wrong_document", "wrong_configuration", "stale_project", "cancelled")
    if (receipt["version"] != 1 or receipt["operation"] != "project.refreshTaggedCad"
            or receipt["externalStaBlocker"] != "wrong_thread"
            or receipt["configuration"] != "Default" or receipt["blockers"] != {key: key for key in expected}
            or not all(digest(receipt[key]) for key in ("inputSha256", "sourceFixtureSha256", "assemblySha256",
                                                           "historicalBuildSha256", "historicalZipSha256"))):
        return False
    if not same_fields(api, ui, ("inputSha256", "projectId", "bodyCount", "anchorCount", "geometryFacts",
                                 "meshFiles", "inventoryFactsSha256")):
        return False
    if not (api["inputSha256"] == receipt["inputSha256"] and api["bodyCount"] == len(api["meshFiles"]) == 5
            and api["anchorCount"] == 6 and len(api["geometryFacts"]) == 2 and digest(api["inventoryFactsSha256"])
            and all(digest(value) for value in (*api["meshFiles"].values(), *api["geometryFacts"].values()))
            and all(digest(run[key]) for run in (api, ui) for key in ("inventorySha256", "projectSha256"))):
        return False
    areas, repeated = api["surfaceAreaM2"], ui["surfaceAreaM2"]
    return (len(areas) > 0 and areas.keys() == repeated.keys()
            and all(positive(value) and positive(repeated[key]) and abs(value - repeated[key]) <= math.ulp(value)
                    for key, value in areas.items()))


def component_estimate(evidence, receipt):
    api, ui = receipt["api"], receipt["solidworks"]
    if (api != ui or api["version"] != 1 or api["operation"] != "component.estimateFromCad"
            or api["configuration"] != "Default" or len(set(api["bodyIds"])) != 4
            or set(api["meshFiles"]) != {body + ".stl" for body in api["bodyIds"]}
            or not all(digest(v) for v in [api["inputSha256"], api["historicalReceiptSha256"], api["estimateSha256"],
                                          *api["meshFiles"].values()])):
        return False
    result = api["result"]
    return (result["classification"] == "bulk" and result["method"] == "alpha_wrap"
            and math.isclose(result["spacing_m"], 0.1227213021, abs_tol=1e-10)
            and math.isclose(result["mass_kg"], 1.0294100105, abs_tol=1e-9)
            and result["estimated_collision_triangles"] == 43
            and set(receipt["blockers"]) == {"wrong_configuration", "stale_project", "missing_component", "cancelled"}
            and all(receipt["workerBlockers"][case] == dict(code=code, published=False, exitCode=1)
                    for case, code in (("foreignGeometry", "wrong_geometry"), ("unknownComponent", "missing_component"))))


def component_preview(evidence, receipt):
    expected_blockers = {"missing_component", "wrong_configuration", "stale_project", "cancelled", "wrong_document", "stale_mount"}
    physical, visual = receipt["physical"]["api"], receipt["visual"]["api"]
    for mode in ("physical", "visual"):
        run = receipt[mode]
        a, b = run["api"], run["solidworks"]
        if (set(run["blockers"]) != expected_blockers or run["externalSta"] != "wrong_thread"
                or a.keys() != b.keys() or not same_fields(a, b, a.keys() - {"workerInputSha256", "receiptSha256"})
                or a["operation"] != "component.preview" or a["version"] != 1
                or a["configuration"] != "Default" or len(set(a["bodies"])) != 4
                or a["outputs"] != a["replay"] or len(a["outputs"]) != 5
                or not {"report.json", "preview.off", "component.jbeam", "component.dae"}.issubset(a["outputs"])
                or len(a["textures"]) != 1 or a["massFitAccepted"] is not True
                or not math.isclose(a["actualMassKg"], 1.0294100104694353, abs_tol=1e-12, rel_tol=0)
                or not all(digest(v) for v in [a["projectPin"], a["buildReceiptSha256"], a["buildZipSha256"],
                           *a["textures"], *a["outputs"].values(), *a["parentFiles"].values(),
                           a["workerInputSha256"], b["workerInputSha256"], a["receiptSha256"], b["receiptSha256"]])):
            return False
    return (physical["qualification"] == "provisional" and physical["mountCount"] == 4
            and physical["counts"] == {"nodes": 47, "beams": 815, "collision_triangles": 44}
            and physical["off"] == [47, 859] and physical["parent"] is None and not physical["parentFiles"]
            and visual["qualification"] == "visual_only" and visual["mountCount"] == 0
            and visual["counts"] == {"nodes": 0, "beams": 0, "collision_triangles": 0} and visual["off"] == [746, 1319]
            and visual["parent"] == evidence["visualParent"] and "geometry.json" in visual["parentFiles"]
            and any(name.endswith(".stl") for name in visual["parentFiles"])
            and physical["component"] == visual["component"] == evidence["component"] != visual["parent"]
            and physical["projectPin"] != visual["projectPin"] and physical["buildZipSha256"] == visual["buildZipSha256"]
            and digest(receipt["workerSha256"]) and digest(receipt["mountReferenceSha256"]))


def assignment_inspection(evidence, receipt):
    if (receipt["version"] != 1 or receipt["operation"] != "component.showAssignment"
            or receipt["component"] != evidence["component"] or receipt["configuration"] != "Default"
            or not digest(receipt["inputSha256"]) or receipt["externalSta"] != "wrong_thread"
            or set(receipt["blockers"]) != {"missing_component","wrong_configuration","invalid_role","wrong_document",
                                          "cancelled","stale_project","stale_assignment"}):
        return False
    roles = receipt["roles"]
    for role, count in (("physical", 4), ("appearance", 1)):
        expected = roles[role]["expected"]
        clients = roles[role]["clients"]
        if (len(set(expected)) != count or len(expected) != count or set(clients) != {"api", "button"}
                or not same_fields(clients["api"], clients["button"], ("receiptSha256", "scaleBefore", "scaleAfter"))):
            return False
        for client in clients.values():
            if (not digest(client["receiptSha256"]) or client["bodyIds"] != expected
                    or not positive(client["scaleBefore"]) or not positive(client["scaleAfter"])
                    or (client["scaleBefore"] != client["scaleAfter"]) != (role == "appearance")):
                return False
    return set(roles["physical"]["expected"]).isdisjoint(roles["appearance"]["expected"])


def physical_assignment(evidence, receipt):
    modes = ["replace", "append", "remove", "clear", "wholeComponents", "replace"]
    hood = receipt["sourceBodyIds"]
    whole = receipt["owningBodyIds"]
    if (receipt["version"] != 1 or receipt["operation"] != "component.editPhysicalAssignment"
            or receipt["component"] != evidence["component"] or receipt["configuration"] != "Default"
            or len(hood) != 4 or len(set(hood)) != 4 or len(whole) != 13 or sorted(set(whole)) != whole
            or not set(hood) <= set(whole) or any(not re.fullmatch(r"body_[a-f0-9]{24}", x) for x in whole)
            or [row["mode"] for row in receipt["steps"]] != modes
            or set(receipt["blockers"]) != {"cancelled", "stale_selection", "conflicting_owner", "wrong_configuration",
                                            "stale_project", "missing_component", "concurrent_edit"}
            or not digest(receipt["inputSha256"])):
        return False
    picks = [[hood[0]], [hood[1]], [hood[0]], [], whole, [hood[2]]]
    expected = [picks[0], sorted(hood[:2]), picks[1], [], whole, picks[5]]
    previous, pin = [], receipt["inputSha256"]
    for row, picked, assigned in zip(receipt["steps"], picks, expected):
        api = row["clients"]["api"]
        if (row["selected"] != picked or row["previous"] != previous or row["expected"] != assigned
                or row["inputSha256"] != pin or api != row["clients"]["button"] or api["bodyIds"] != assigned
                or api["method"] != "stiff_panel" or not digest(api["receiptSha256"])
                or not digest(api["projectSha256"]) or api["projectSha256"] == pin):
            return False
        previous, pin = assigned, api["projectSha256"]
    return True


def companion_exclusion(evidence, receipt):
    if (receipt["version"] != 1 or receipt["operation"] != "component.excludeCopiedBodies"
            or receipt["nativeRun"] != evidence["nativeRun"]):
        return False
    pin_fields = {"InputReceiptSha256", "InputWorkingProjectSha256", "InputSourceProjectSha256",
                  "SavedReceiptSha256", "SavedWorkingProjectSha256", "SavedSourceProjectSha256"}
    negative = {"foreign owner rejected", "cancelled exclusion returned before saving", "different selected body rejected",
                "stale source project rejected", "stale companion rejected",
                "negative cases preserved source, working project, CAD and receipt"}
    observed = {"hidden body and native identities persist after reopening", "native mate stays solved with both entities",
                "native 3D sketch relations stay external and resolved", "physical export contains only the retained body"}
    for mode in ("exclusion", "recovery"):
        pair = receipt["cases"][mode]
        for client in ("button", "api"):
            case = pair[client]
            pins = case["pins"]
            if (case["configuration"] != "Default" or case["recovered"] != (mode == "recovery")
                    or case["removedCopy"] != "TaggedBody_0002" or case["retainedCopy"] != "TaggedBody_0001"
                    or case["removedSourceBody"] == case["retainedSourceBody"] or not case["group"]
                    or any(not re.fullmatch(r"body_[a-f0-9]{24}", case[k]) for k in
                           ("removedSourceBody", "retainedSourceBody", "retainedWorkingBody"))
                    or not isinstance(case["nativeProcess"], int) or case["nativeProcess"] <= 0
                    or case["addInSha256"] != evidence["addInSha256"] or not digest(case["addInSha256"])
                    or set(case["reopenedNativeChecks"]) != observed
                    or set(case["blockers"]) != (negative if client == "api" else set())
                    or set(pins) != pin_fields or not all(digest(v) for v in pins.values())
                    or not digest(case["receiptSha256"]) or not digest(case["fixtureLogSha256"])
                    or pins["InputReceiptSha256"] == pins["SavedReceiptSha256"]
                    or (pins["SavedSourceProjectSha256"] == pins["InputSourceProjectSha256"]) != (mode == "recovery")
                    or (mode == "recovery" and not digest(case["previousReceiptSha256"]))
                    or (mode == "exclusion" and case["previousReceiptSha256"] is not None)):
                return False
        if any(pair["api"][k] != pair["button"][k] for k in ("removedSourceBody", "retainedSourceBody")):
            return False
    return True


def component_group_creation(evidence, receipt):
    expected = [("Door panel", "panel", "panel", "panel"), ("Door panel 2", "panel", "panel", "panel"),
                ("Unassigned trim", "", "", "auto"), ("Frame candidate", "frame", "", "auto")]
    guards = receipt["offline"]
    if (receipt["version"] != 1 or receipt["operation"] != "component.createGroup" or len(receipt["steps"]) != len(expected)
            or receipt["nativeRun"] != evidence["nativeRun"] or receipt["hostProcess"] <= 0
            or set(receipt["blockers"]) != {"invalid_role", "cancelled", "stale_project"}
            or guards["workingBlocker"] != "source_project" or guards["unavailableSource"] is not True
            or not all(digest(x) for x in (guards["workingProjectSha256"], guards["offlineInputSha256"], guards["offlineSavedSha256"],
                                          receipt["inputSha256"], receipt["catalogSha256"], receipt["addInSha256"]))
            or guards["offlineInputSha256"] == guards["offlineSavedSha256"]):
        return False
    for client in ("button", "api"):
        previous = receipt["inputSha256"]
        identities = set()
        for row, values in zip(receipt["steps"], expected):
            saved = row["clients"][client]
            if (tuple(row[k] for k in ("name", "requested", "assigned", "representation")) != values
                    or saved["previousPin"] != previous or saved["projectPin"] == previous or not digest(saved["projectPin"])
                    or not digest(saved["receiptSha256"]) or not re.fullmatch(r"[a-f0-9]{32}", saved["component"])
                    or saved["component"] in identities):
                return False
            previous = saved["projectPin"]
            identities.add(saved["component"])
    return True


def alignment_matrix_matches(matrix, offset_mm, degrees):
    if len(matrix) != 16 or matrix[12:] != [0, 0, 0, 1]:
        return False
    # Trace the three unit vectors through the rotations in order, independently of the add-in's matrix expansion.
    x, y, z = (math.radians(v) for v in degrees)
    for column, (i, j, k) in enumerate(((1, 0, 0), (0, 1, 0), (0, 0, 1))):
        j, k = j * math.cos(x) - k * math.sin(x), j * math.sin(x) + k * math.cos(x)
        i, k = i * math.cos(y) + k * math.sin(y), -i * math.sin(y) + k * math.cos(y)
        i, j = i * math.cos(z) - j * math.sin(z), i * math.sin(z) + j * math.cos(z)
        if any(not math.isclose(matrix[4 * row + column], v, rel_tol=0, abs_tol=1e-12) for row, v in enumerate((i, j, k))):
            return False
    return all(math.isclose(matrix[4 * row + 3], v / 1000, rel_tol=0, abs_tol=1e-12) for row, v in enumerate(offset_mm))


def appearance_alignment(evidence, receipt):
    expected = [([120, -35, 7], [30, -45, 70]), ([0, 0, 0], [0, 0, 0])]
    guards = receipt["offline"]
    if (receipt["operation"] != "component.alignAppearance" or receipt["version"] != 1
            or receipt["nativeRun"] != evidence["nativeRun"] or receipt["runtime"] != evidence["solidWorksRevision"]
            or receipt["hostProcess"] <= 0 or len(receipt["steps"]) != 2 or not digest(receipt["addInSha256"])
            or sorted(guards["blockers"]) != sorted(["missing_appearance", "missing_component", "cancelled", "stale_project"] + ["invalid_alignment"] * 3)
            or not digest(guards["absentCadInput"]) or not digest(guards["absentCadSave"]) or guards["absentCadInput"] == guards["absentCadSave"]
            or receipt["dialogBlockers"] != ["cancelled", "stale_project"]):
        return False
    previous = receipt["inputSha256"]
    for row, (offset, angles) in zip(receipt["steps"], expected):
        clients = row["clients"]
        if (row["offsetMm"] != offset or row["rotationDegrees"] != angles or row["packageState"] != "pending"
                or not alignment_matrix_matches(row["transform"], offset, angles)
                or not digest(previous) or row["inputSha256"] != previous or clients["api"] != clients["button"]
                or not digest(clients["api"]["receiptSha256"]) or not digest(clients["api"]["savedSha256"])
                or clients["api"]["savedSha256"] == previous):
            return False
        previous = clients["api"]["savedSha256"]
    return True


def visual_assignment(evidence, receipt):
    physical, visual = receipt["physicalBodyIds"], receipt["visualBodyIds"]
    clients = receipt["clients"]
    required = {"cancelled", "stale_selection", "wrong_configuration", "missing_component", "stale_project",
                "wrong_document", "moving_shaft_members", "configured_coilover"}
    if (receipt["version"] != 1 or receipt["operation"] != "component.saveVisualAssignment"
            or receipt["nativeRun"] != evidence["nativeRun"] or receipt["runtime"] != evidence["solidWorksRevision"]
            or receipt["hostProcess"] <= 0 or not digest(receipt["addInSha256"]) or not digest(receipt["inputSha256"])
            or len(set(physical)) != 4 or len(visual) != 1 or set(physical) & set(visual)
            or not all(re.fullmatch(r"body_[a-f0-9]{24}", v) for v in physical + visual)
            or set(receipt["blockers"]) != required or clients["api"] != clients["button"]):
        return False
    result = clients["api"]
    return (result["packageState"] == "pending" and result["savedSha256"] != receipt["inputSha256"]
            and digest(result["savedSha256"]) and digest(result["receiptSha256"])
            and all(result["reopened"][role]["bodyIds"] == sorted(ids) and digest(result["reopened"][role]["receiptSha256"])
                    for role, ids in (("physical", physical), ("appearance", visual))))


def appearance_packaging(evidence, receipt):
    clients = receipt["clients"]
    guards = receipt["guards"]
    if (receipt["version"] != 1 or receipt["operation"] != "component.packageAppearances"
            or receipt["nativeRun"] != evidence["nativeRun"] or receipt["runtime"] != evidence["solidWorksRevision"]
            or receipt["hostProcess"] <= 0 or receipt["components"] != 66 or receipt["members"] != 68
            or set(clients) != {"api", "button", "build-button", "recovery"}
            or set(guards["blockers"]) != {"cancelled", "stale_baseline", "stale_project", "invalid_transform", "baseline_mismatch"}
            or guards["rootsBefore"] != guards["rootsAfter"] or not digest(guards["recoveryPin"])
            or not all(digest(receipt[k]) for k in ("addInSha256", "inputSha256", "baselineReceiptSha256", "baselinePhysicsSha256", "baselineArchiveSha256"))):
        return False
    expected = clients["api"]
    for result in clients.values():
        mesh = result["mesh"]
        if (result["physicsSha256"] != receipt["baselinePhysicsSha256"] or result["payloadSha256"] != expected["payloadSha256"]
                or not all(digest(result[k]) for k in ("archiveSha256", "projectSha256", "payloadSha256", "receiptSha256"))
                or mesh != expected["mesh"] or mesh["vertices"] != 288 or mesh["body"] != "body_bc29cd2b3ff64c71af479ad9"
                or not digest(mesh["daeSha256"]) or not 0 <= mesh["maxErrorMetres"] <= 1e-8):
            return False
    return True


def imported_template_reset(evidence, receipt):
    clients = receipt["clients"]
    guards = receipt["guards"]
    if (receipt["version"] != 1 or receipt["operation"] != "project.resetImportedTemplate"
            or receipt["nativeRun"] != evidence["nativeRun"] or receipt["runtime"] != evidence["solidWorksRevision"]
            or receipt["groups"] != 66 or receipt["members"] != 67 or receipt["priorAnchors"] != 235 or receipt["priorConnections"] != 94
            or set(clients) != {"api", "button"} or receipt["hostProcess"] == guards["process"]
            or min(receipt["hostProcess"], guards["process"]) <= 0
            or set(guards["blockers"]) != {"stale_project", "stale_template", "stale_template_snapshot", "cancelled", "concurrent_edit", "interrupted"}
            or not all(digest(receipt[k]) for k in ("addInSha256", "inputSha256", "templateSha256", "snapshotSha256"))):
        return False
    for result in clients.values():
        if (result["backupSha256"] != receipt["inputSha256"]
                or not all(digest(result[k]) for k in ("archiveSha256", "projectSha256", "definitionSha256", "physicsSha256", "payloadSha256", "receiptSha256"))):
            return False
    return same_fields(clients["api"], clients["button"], ("physicsSha256", "definitionSha256", "payloadSha256"))


def physics_template_import(evidence, receipt):
    clients = receipt["clients"]
    if (receipt["version"] != 1 or receipt["operation"] != "project.importPhysicsTemplate"
            or receipt["nativeRun"] != evidence["nativeRun"] or receipt["runtime"] != evidence["solidWorksRevision"]
            or receipt["groups"] != 66 or receipt["members"] != 67 or set(clients) != {"api", "button"}
            or len({receipt[k] for k in ("solidWorksPid", "buttonProcess", "automationProcess")}) != 3
            or not all(receipt[k] > 0 for k in ("solidWorksPid", "buttonProcess", "automationProcess"))
            or set(receipt["blockers"]) != {"stale_project", "stale_template", "stale_template_snapshot", "cancelled",
                                           "project_not_empty", "fork_failed", "picker_dismissed", "picker_stale"}
            or not all(digest(receipt[k]) for k in ("inputSha256", "snapshotSha256", "templateSha256", "addInSha256"))):
        return False
    return (same_fields(clients["api"], clients["button"], ("physicsSha256", "definitionSha256", "payloadSha256"))
            and all(all(digest(v[k]) for k in ("receiptSha256", "projectSha256", "definitionSha256", "physicsSha256",
                                               "archiveSha256", "payloadSha256")) for v in clients.values()))


CHECKERS = {"project-import-template": physics_template_import, "project-reset-template": imported_template_reset, "component-package-appearances": appearance_packaging, "component-align-appearance": appearance_alignment, "component-visual-assignment": visual_assignment, "component-create-group": component_group_creation, "companion-body-exclusion": companion_exclusion, "component-physical-assignment": physical_assignment, "component-assignment-inspect": assignment_inspection, "component-preview-cad": component_preview, "component-estimate-cad": component_estimate, "tagged-cad-refresh": tagged_cad_parity, "package-scenario-suite": scenario_suite_parity, "package-attachment-checks": attachment_parity, "build-vehicle-calibration": build_vehicle_calibration, "package-archive-spawn": archive_spawn, "component-mount-capture": mount_capture, "runtime-ui": game_variant, "portable-contract": portable, "runtime-identity": identity,
            "recorded-sweep": sweep, "sweep-client": sweep, "api-expansion": expanded_operations}


def fresh_project_creation(evidence, receipt):
    guards = receipt["guards"]
    modes = receipt["modes"]
    pins = ("addInSha256", "documentSha256", "catalogSha256", "seedSha256", "seedProfileSha256")
    blockers = {"stale_document", "invalid_mode", "cancelled", "stale_project", "stale_profile",
                "wrong_document", "invalid_layout"}
    expected_race = {"occupiedRejected": True, "partialProject": False, "occupiedProfilePreserved": True,
                     "accepted": 1, "publishedPair": True}
    if (receipt["version"] != 1 or receipt["operation"] != "project.createFresh"
            or not receipt["runtime"] or receipt["runtime"] != evidence["solidWorksRevision"]
            or not receipt["nativeRun"] or receipt["nativeRun"] != evidence["nativeRun"]
            or not all(type(pid) is int and pid > 0 for pid in (receipt["hostProcess"], guards["process"]))
            or receipt["hostProcess"] == guards["process"] or set(modes) != {"authored", "legacy", "layout"}
            or set(guards["blockers"]) != blockers or len(guards["blockers"]) != len(blockers)
            or receipt["contention"] != expected_race
            or not all(digest(receipt[key]) and receipt[key] == evidence[key] for key in pins)):
        return False
    ids = set()
    for mode in modes.values():
        clients = mode["clients"]
        if (not mode["choices"] or not mode["roles"] or len(set(mode["roles"])) != len(mode["roles"])
                or set(clients) != {"button", "api"}
                or not same_fields(clients["button"], clients["api"], ("profileSha256", "normalizedProjectSha256"))):
            return False
        for client in clients.values():
            identity = client["projectId"]
            if (not re.fullmatch("[0-9a-f]{32}", identity) or identity in ids
                    or not all(digest(client[key]) for key in ("projectSha256", "profileSha256", "receiptSha256", "normalizedProjectSha256"))):
                return False
            ids.add(identity)
    return (modes["authored"]["choices"] == modes["legacy"]["choices"] != modes["layout"]["choices"]
            and set(modes["authored"]["roles"]) < set(modes["legacy"]["roles"]))


CHECKERS["project-create-from-cad"] = fresh_project_creation


def delivery_inspection(evidence, receipt):
    a, b = receipt["cases"]["A"], receipt["cases"]["B"]
    return (receipt["version"] == 1 and receipt["operation"] == evidence["operation"] == "package.inspectDelivery"
            and evidence["buttons"] == ["refresh-status", "follow-latest-package"]
            and receipt["build"] == evidence["addInSha256"] and digest(receipt["build"])
            and receipt["run"] == evidence["run"] and receipt["legacy"] == "unattributed"
            and receipt["guards"]["ui"] == ["wrong_identity"] and set(receipt["guards"]["api"]) == {"wrong_identity", "stale_receipt"}
            and receipt["preservation"] == {"api": 10, "ui": 10} and set(receipt["raw"]) == {"api", "ui"}
            and all(digest(pin) for pin in receipt["raw"].values())
            and all(digest(row[k]) for row in (a, b) for k in ("receipt", "archive", "installed", "uiTextSha256", "projectSha256"))
            and (a["selection"], b["selection"]) == ("explicit", "latest")
            and (a["state"], b["state"]) == ("matching", "different")
            and a["archive"] == a["installed"] == b["installed"] != b["archive"]
            and a["project"] == b["project"] and a["namespace"] == b["namespace"]
            and a["receipt"] != b["receipt"] and a["projectSha256"] != b["projectSha256"]
            and a["uiTextSha256"] != b["uiTextSha256"] and a["title"] != b["title"])


CHECKERS["package-inspect-delivery"] = delivery_inspection

def saved_project_open(evidence, receipt):
    fixtures = receipt["fixtures"]
    if (receipt["version"] != 1 or receipt["operation"] != "project.openSaved"
            or receipt["run"] != evidence["nativeRun"] or receipt["runtime"] != evidence["solidWorksRevision"]
            or not digest(receipt["addInSha256"]) or evidence["addInSha256"] != receipt["addInSha256"]
            or not all(type(pid) is int and pid > 0 for pid in (receipt["nativePid"], receipt["clientPid"]))
            or receipt["nativePid"] == receipt["clientPid"]
            or not receipt["runtime"] or set(fixtures) != {"A", "B"}
            or any(fixtures["A"][key] == fixtures["B"][key]
                   for key in ("projectId", "document", "projectSha256", "profileSha256"))
            or not all(digest(row[key]) for row in fixtures.values()
                       for key in ("projectSha256", "profileSha256", "documentSha256"))
            or set(receipt["uiGuards"]) != {"picker_cancel", "missing_project", "wrong_identity", "wrong_document"}
            or set(receipt["apiGuards"]) != {"missing_project", "stale_project", "stale_profile", "wrong_identity", "wrong_document"}
            or receipt["legacyAssociation"] is not True or receipt["defaultProfile"] is not True):
        return False
    routes = {"ui": ("explicitA", "detachedB", "resumeB", "resumeA", "standaloneA"),
              "api": ("explicitA", "explicitB", "resumeA", "resumeB")}
    for client, names in routes.items():
        observed = receipt["observations"][client]
        if set(observed) != set(names):
            return False
        for name in names:
            if (not same_fields(observed[name], fixtures[name[-1]], ("projectId", "projectSha256", "profileSha256", "document"))
                    or observed[name]["selection"] != ("assembly" if name.startswith("resume") else "explicit")):
                return False
    return True


CHECKERS["project-open-saved"] = saved_project_open


def companion_opening(evidence, receipt):
    results = receipt["observations"]
    roles = {"source-button": {"source"}, "previous-button": {"previous"}, "api": {"source", "previous"}}
    if not (type(receipt["version"]) is int and receipt["version"] == 1
            and receipt["operation"] == evidence["operation"] == "companion.openLinked"
            and set(results) == set(roles) and all(set(results[mode]) == roles[mode] for mode in roles)
            and digest(receipt["archive"]) and receipt["archive"] == evidence["archiveSha256"]
            and digest(receipt["current"]) and receipt["current"] == evidence["currentReceiptSha256"]
            and digest(receipt["addInSha256"]) and receipt["addInSha256"] == evidence["addInSha256"]
            and isinstance(receipt["runtime"], str) and receipt["runtime"].strip()
            and receipt["runtime"] == evidence["solidWorksRevision"]
            and isinstance(receipt["guards"], list) and len(receipt["guards"]) == 2
            and set(receipt["guards"]) == {"unrelated_link", "stale_receipt"}
            and isinstance(receipt["receipts"], dict)
            and set(receipt["receipts"]) == set(evidence["runs"]) and len(receipt["receipts"]) == 3
            and all(digest(pin) for pin in receipt["receipts"].values())):
        return False
    for role in ("source", "previous"):
        observed = results["api"][role]
        if not (results[role + "-button"][role] == observed and observed["association"] == role
                and all(digest(observed[key]) for key in ("input", "working", "profile", "assembly"))
                and observed["identity"] == evidence["workingProjectId"]
                and resolved_configuration(observed["configuration"])):
            return False
    return (results["api"]["source"]["input"] != results["api"]["previous"]["input"] and
            same_fields(results["api"]["source"], results["api"]["previous"], ("working", "profile", "identity", "assembly", "configuration")))


CHECKERS["companion-open-linked"] = companion_opening


def verdict(root, gate, evidence):
    # A claim of failure always wins over a top-level approval. Existing manual checklists are prose.
    checks = evidence.get("checks")
    if (evidence.get("decision") != "passed" or not isinstance(checks, list) or not checks
            or not all(isinstance(item, str) and item.strip() for item in checks)):
        return "failed"
    checker = CHECKERS.get(gate["id"])
    if checker is None:
        return "reviewed"
    try:
        raw = (root / "receipts" / (gate["id"] + ".json")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != gate["receiptSha256"]:
            return "failed"
        receipt = json.loads(raw, object_pairs_hook=unique_fields if gate["id"] == "companion-open-linked" else None)
        if gate["id"] in ("runtime-identity", "recorded-sweep", "sweep-client") and not matches_builds(root, gate, receipt):
            return "failed"
        return "verified" if checker(evidence, receipt) else "failed"
    except (OSError, KeyError, TypeError, ValueError, UnicodeError):
        return "failed"
