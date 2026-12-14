"""Plan, submit and retrieve revision-pinned harness jobs in a local job store."""
import argparse
from contextlib import closing, contextmanager, redirect_stdout
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid

from capture_manifest import digest
from runtime_record import inspect_revision, matches_variant, numerical_acceptance, record, recorded_runtime


TERMINAL = {"completed", "failed", "cancelled"}
PROTOCOL = "vehicle.acceleration/v1"


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def protocol_digest():
    from calibration_worker import HARNESS
    sources = Path(HARNESS) / "frame_harness"
    signatures = {path.relative_to(sources).as_posix(): digest(path)
                  for path in sources.rglob("*") if path.suffix in {".lua", ".py"}}
    if "vehicle.py" not in signatures or "lua/vehicle_recorder.lua" not in signatures:
        raise ValueError("Recording harness is incomplete")
    signatures["adapter/runtime_record.py"] = digest(Path(__file__).with_name("runtime_record.py"))
    return hashlib.sha256(canonical(signatures).encode()).hexdigest()


def plan(package, revision, scenario="acceleration", repeats=1, *, version=2, no_ui=False,
         protocol=None, runtime="BeamNG.drive", requested_score=None):
    if type(version) is not int or version not in (1, 2):
        raise ValueError("Unsupported vehicle plan version")
    if scenario not in ("acceleration","settle") or type(repeats) is not int or repeats < 1:
        raise ValueError("Select the acceleration or settle protocol and a positive integer repeat count")
    if protocol not in (None, f"vehicle.{scenario}/v1") or runtime != "BeamNG.drive":
        raise ValueError("Select BeamNG.drive and the scenario's registered v1 protocol for a vehicle score")
    build, _, _, variant = inspect_revision(package, revision)
    implementation = protocol_digest()
    from frame_harness.vehicle_protocols import SCENARIO_LIMITS
    result = dict(version=version, scoreLimits=deepcopy(SCENARIO_LIMITS[scenario]), protocol=f"vehicle.{scenario}/v1", runtime="BeamNG.drive", scenario=scenario,
                implementation=implementation, repeats=repeats, snapshot=variant["snapshot"],
                revision=revision, zipSha256=build["zip_sha256"], deviceId=variant["deviceId"],
                runtimeDevice=variant["runtimeDevice"], effectiveRatio=variant["effectiveRatio"])
    if version == 2:
        import numpy
        import platform
        result["scorerEnvironment"] = {"python": platform.python_version(), "numpy": numpy.__version__}
    if no_ui:
        result["runtimeMode"] = "no_ui"
    if requested_score is not None:
        if requested_score != "scenario" and requested_score not in result["scoreLimits"]:
            raise ValueError("Select scenario or a named check from " + ", ".join(sorted(result["scoreLimits"])))
        result["requestedScore"] = requested_score
    return result


@dataclass(frozen=True, slots=True, init=False)
class VerifiedVehiclePlan:
    """A package path and immutable snapshot issued together by the vehicle planner."""
    package: str
    _json: str

    def __init__(self, package, revision, scenario="acceleration", repeats=1, **options):
        package = str(Path(package).resolve())
        verified = plan(package, revision, scenario, repeats, **options)
        object.__setattr__(self, "package", package)
        object.__setattr__(self, "_json", canonical(verified))

    def as_dict(self):
        return json.loads(self._json)

    @classmethod
    def from_saved(cls, package, saved):
        if not isinstance(saved, dict):
            raise ValueError("Supply a vehicle plan from test.plan")
        try:
            actual = cls(package, saved["revision"], saved["scenario"], saved["repeats"],
                         version=saved["version"], no_ui=saved.get("runtimeMode") == "no_ui",
                         protocol=saved["protocol"], runtime=saved["runtime"], requested_score=saved.get("requestedScore"))
        except KeyError as error:
            raise ValueError("Incomplete test plan: " + str(error)) from error
        if actual.as_dict().get("scorerEnvironment") != saved.get("scorerEnvironment"):
            raise ValueError(f"Use the pinned scorer environment {saved.get('scorerEnvironment')}.")
        submitted = canonical(saved)
        # JSON numbers can round-trip through MATLAB as 7 or 7.0. Preserve the submitted
        # wire representation for exact retries, and keep booleans distinct from numbers.
        if submitted != actual._json:
            def numbers(raw):
                return json.loads(raw, parse_int=lambda n: ("number", Decimal(n)),
                                  parse_float=lambda n: ("number", Decimal(n)))
            if numbers(submitted) != numbers(actual._json):
                raise ValueError("Pinned package or harness changed since planning")
            object.__setattr__(actual, "_json", submitted)
        return actual


def connect(root):
    root.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(root / "jobs.sqlite3", timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY, request TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
        active INTEGER DEFAULT 0, cancel INTEGER DEFAULT 0, reason TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS repeats (
        job TEXT NOT NULL, number INTEGER NOT NULL, receipt TEXT NOT NULL,
        sha256 TEXT NOT NULL, PRIMARY KEY (job, number))""")
    db.execute("CREATE TABLE IF NOT EXISTS build_receipts (job TEXT PRIMARY KEY, sha256 TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS vehicle_attempts (
        job TEXT NOT NULL, number INTEGER NOT NULL, spawn_job TEXT NOT NULL UNIQUE,
        PRIMARY KEY (job, number))""")
    db.execute("""CREATE TABLE IF NOT EXISTS sweep_jobs (job TEXT, point INTEGER, kind TEXT, child TEXT,
                PRIMARY KEY(job, point, kind))""")
    return db


def status(db, job):
    row = db.execute("""SELECT id,state,active,cancel,reason,request,
        (SELECT count(*) FROM repeats WHERE job=jobs.id) AS recorded
        FROM jobs WHERE id=?""", (job,)).fetchone()
    if row is None:
        raise ValueError("Unknown job ID")
    return dict(jobId=row["id"], state=row["state"], activeRepeat=row["active"],
                cancelRequested=bool(row["cancel"]), reason=row["reason"], recordedRepeats=row["recorded"],
                plan=json.loads(row["request"])["plan"])


def _request_key(request_id):
    if not request_id.strip():
        raise ValueError("Supply a nonempty caller request ID")
    return hashlib.sha256(request_id.encode()).hexdigest()


def _persist(db, request_id, prepared, *, parent_job=None, **vehicle_options):
    from build_jobs import PreparedBuild
    from sweep_jobs import PreparedSweep, selected_package
    if type(prepared) is VerifiedVehiclePlan:
        request = _vehicle_request(prepared.package, prepared.as_dict(), **vehicle_options)
    elif type(prepared) in (PreparedBuild, PreparedSweep) and not vehicle_options:
        request = json.loads(prepared.payload)
    else:
        raise TypeError("Store only an owner-issued vehicle plan, build or sweep")
    if parent_job is not None:
        request["parentJob"] = parent_job
    job = _request_key(request_id)
    data = canonical(request)
    existing = db.execute("SELECT request FROM jobs WHERE id=?", (job,)).fetchone()
    if existing:
        if existing[0] != data:
            raise ValueError("Request ID already identifies different inputs")
        return job
    pin = request["plan"]
    if type(prepared) is VerifiedVehiclePlan:
        VerifiedVehiclePlan.from_saved(prepared.package, pin)
    elif type(prepared) is PreparedSweep and "packages" in pin:
        for index in range(len(pin["values"])):
            selected_package(pin, index)
    else:
        from capture_manifest import verify
        verify(request["manifest"], pin["snapshot"])
    with db:
        db.execute("INSERT OR IGNORE INTO jobs(id,request) VALUES(?,?)", (job, data))
        existing, = db.execute("SELECT request FROM jobs WHERE id=?", (job,)).fetchone()
        if existing != data:
            raise ValueError("Request ID already identifies different inputs")
    return job


def submit_prepared_job(db, request_id, prepared, *, parent_job=None):
    from build_jobs import PreparedBuild
    from sweep_jobs import PreparedSweep
    if type(prepared) not in (PreparedBuild, PreparedSweep):
        raise TypeError("Submit a PreparedBuild or PreparedSweep created by its owner")
    return _persist(db, request_id, prepared, parent_job=parent_job)


def _vehicle_request(package, pin, game, profile, startup_timeout=None, parent_job=None):
    request = dict(plan=pin, package=str(Path(package).resolve()),
                   game=str(Path(game).resolve()), profile=str(Path(profile).resolve()))
    if startup_timeout is not None:
        if type(startup_timeout) is not int or startup_timeout < 1:
            raise ValueError("Startup timeout must be a positive integer")
        request["startupTimeout"] = startup_timeout
    if parent_job is not None:
        request["parentJob"] = parent_job
    return request


def submit_vehicle(db, request_id, verified: VerifiedVehiclePlan, *, game, profile, startup_timeout=None, parent_job=None):
    if type(verified) is not VerifiedVehiclePlan:
        raise TypeError("Submit a VerifiedVehiclePlan from the vehicle planner")
    return _persist(db, request_id, verified, game=game, profile=profile,
                    startup_timeout=startup_timeout, parent_job=parent_job)


def submit_saved_vehicle(db, request_id, package, saved, **options):
    # A retry returns the original job even if its package has since been moved.
    job = _request_key(request_id)
    row = db.execute("SELECT request FROM jobs WHERE id=?", (job,)).fetchone()
    if row:
        if row[0] != canonical(_vehicle_request(package, saved, **options)):
            raise ValueError("Request ID already identifies different inputs")
        return job
    return submit_vehicle(db, request_id, VerifiedVehiclePlan.from_saved(package, saved), **options)


def cancel(db, job):
    with db:
        db.execute("""UPDATE jobs SET cancel=1,
            state=CASE WHEN state='queued' THEN 'cancelled' ELSE state END
            WHERE id=? AND state IN ('queued','running')""", (job,))
    return status(db, job)


@contextmanager
def execution_lock(folder):
    # A process exit releases the OS lock. SQLite transactions stay short so other clients can poll.
    folder.mkdir(exist_ok=True)
    with (folder / "executor.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            acquire = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            acquire = lambda: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            acquire()
        except (BlockingIOError, PermissionError):
            yield False
        else:
            yield True


class Cancellation:
    def __init__(self, db, job, parent=None):
        self.db, self.job, self.parent = db, job, parent

    def is_set(self):
        return bool(self.db.execute("SELECT max(cancel) FROM jobs WHERE id IN (?,?)", (self.job, self.parent)).fetchone()[0])


def checked_receipt(path, expected):
    """Read historical evidence without treating it as authority to credit a new repeat."""
    return checked_record(path, expected)[0]


def _matches_score(receipt, scored):
    fields = {"scenario": "scenario", "scenarioStatus": "status", "qualificationStatus": "qualification_status",
              "recordingStatus": "recording_status", "observed": "api_observed", "spawned": "api_spawn",
              "metrics": "metrics", "checks": "checks", "telemetrySha256": "telemetry_sha256"}
    return all(key in receipt and source in scored and canonical(receipt[key]) == canonical(scored[source])
               for key, source in fields.items())


def _replay_score(path, receipt, request):
    from frame_harness.vehicle import SCENARIOS, analyze
    plan = request["plan"]
    build, _, raw, _ = inspect_revision(request["package"], plan["revision"])
    if build["zip_sha256"] != plan["zipSha256"]:
        raise ValueError("Vehicle package changed before scoring")
    trace = (path.parent / receipt["telemetry"]).resolve()
    if trace.name != "vehicle.csv":
        raise ValueError("Expected the original vehicle.csv recording")
    inputs = ("vehicle.csv", "completion.json", "spawn.json", "compiled.json", "job.json", "build_manifest.json", "final.png",
              "render_meshes.json", "diagnostic-ballast.json", "motion_diagnostics.json")
    with tempfile.TemporaryDirectory(prefix="vehicle-score-") as scratch:
        folder = Path(scratch)
        pins = {}
        for name in inputs:
            source = trace.parent / name
            if source.is_file():
                data = source.read_bytes()
                (folder / name).write_bytes(data)
                pins[source] = hashlib.sha256(data).hexdigest()
        manifest = json.loads(raw)
        recorded = json.loads((folder / "build_manifest.json").read_bytes())
        job = json.loads((folder / "job.json").read_bytes())
        if canonical(recorded) != canonical(manifest) or canonical(job.get("manifest")) != canonical(manifest):
            raise ValueError("Recording replay requires the selected manifest in both archived records")
        spawn = receipt["spawned"]
        if (job.get("id") != spawn["job_id"] or job.get("session_id") != spawn["session_id"]
                or job.get("model") != manifest["model"] or job.get("config") != manifest["config"]
                or job.get("scenario") != plan["scenario"] or job.get("duration") != SCENARIOS[plan["scenario"]]
                or job.get("no_ui", False) is not (plan.get("runtimeMode") == "no_ui")):
            raise ValueError("Recording replay found a different archived job")
        completion = json.loads((folder / "completion.json").read_bytes())
        if "vehicleId" in completion and (type(completion["vehicleId"]) is not int or
                                          completion["vehicleId"] != receipt["spawned"]["vehicleId"]):
            raise ValueError("Recording replay found a different completed vehicle")
        replay = analyze(folder, manifest, plan["scenario"], completion)
        if not _matches_score(receipt, replay):
            raise ValueError("Recording differs from replay of the original vehicle evidence")
        if any((digest(source) if source.is_file() else None) != pins.get(source)
               for source in (trace.parent / name for name in inputs)):
            raise ValueError("Recording evidence changed during scoring")


def checked_record(path, expected, *, pinned=None, admitting=False):
    data = path.read_bytes()
    receipt_hash = hashlib.sha256(data).hexdigest()
    if pinned is not None and pinned != receipt_hash:
        raise ValueError("Recorded receipt changed")
    receipt = json.loads(data)
    observed = receipt.get("observed", {})
    spawn = receipt.get("spawned", {})
    if receipt.get("recordingCompleted") is not True or receipt.get("recordingStatus") != "completed":
        raise ValueError(receipt.get("reason") or "Recording incomplete")
    if receipt.get("scenarioStatus") not in ("passed", "failed"):
        raise ValueError("Recording scenario status is invalid")
    if not isinstance(spawn, dict) or not isinstance(receipt.get("runtime", {}), dict):
        raise ValueError("Recording contains invalid instance or runtime evidence")
    if "runtimeMode" in expected and receipt.get("runtime", {}).get("mode") != expected["runtimeMode"]:
        raise ValueError("Recording runtime mode differs from plan")
    runtime_session = receipt.get("runtime", {}).get("sessionId")
    if runtime_session is not None and runtime_session != spawn.get("session_id"):
        raise ValueError("Recording runtime session differs from the spawned instance")
    checks = receipt.get("checks", {})
    if not isinstance(checks, dict) or any(type(value) is not bool for value in checks.values()):
        raise ValueError("Recording contains invalid scenario checks")
    verdict = receipt.get("scenarioStatus")
    scope = receipt.get("qualificationStatus")
    if (verdict not in ("passed", "failed") or scope not in ("not_qualified", "scenario_verified")
            or (scope == "scenario_verified" and verdict != "passed")
            or (verdict == "passed" and not checks)
            or (checks and (verdict == "passed") != all(checks.values()))):
        raise ValueError("Recording scenario verdict or qualification differs from its checks")
    if "numericalAcceptance" in receipt:
        claimed = receipt["numericalAcceptance"]
        actual = numerical_acceptance(checks, expected["scoreLimits"], True)
        if not isinstance(claimed, dict) or any(canonical(claimed.get(key)) != canonical(value)
                                               for key, value in actual.items()):
            raise ValueError("Recording numerical acceptance differs from the named protocol checks")
    score = expected.get("requestedScore", "scenario")
    if score != "scenario" and type(checks.get(score)) is not bool:
        raise ValueError("Recording omitted the requested score: " + score)
    if (receipt["requestedRevision"] != expected["revision"] or receipt["snapshot"] != expected["snapshot"]
            or receipt["zipSha256"] != expected["zipSha256"] or receipt["scenario"] != expected["scenario"]
            or not matches_variant(observed, expected, spawn.get("vehicleId"))
            or any(not isinstance(spawn.get(key), str) or not spawn[key] for key in ("job_id", "session_id"))):
        raise ValueError("Recording identity differs from plan")
    telemetry = (path.parent / receipt["telemetry"]).resolve()
    if not telemetry.is_relative_to(path.parent.resolve()) or digest(telemetry) != receipt["telemetrySha256"]:
        raise ValueError("Recording telemetry differs from receipt")
    if admitting:
        if verdict == "passed" and any(key not in checks for key in expected["scoreLimits"]):
            raise ValueError("Passing recording omitted named protocol checks")
        # Admission uses the scorer's original result, including for a legacy plan.
        # Previously committed evidence remains readable without rerunning that scorer.
        result_path = telemetry.with_name("result.json")
        if not result_path.is_file():
            raise ValueError("Missing original harness result for this repeat")
        scored = json.loads(result_path.read_bytes())
        if scored.get("telemetry_sha256") != receipt["telemetrySha256"]:
            raise ValueError("Recording differs from the trace scored by the harness")
        if not _matches_score(receipt, scored):
            raise ValueError("Recording disagrees with the original harness result")
        runtime = recorded_runtime(telemetry.parent)
        if runtime["mode"] != expected.get("runtimeMode", "rendered"):
            raise ValueError("Recording runtime mode differs from plan")
        if (runtime != receipt.get("runtime") or runtime["sessionId"] != spawn["session_id"] or
                runtime["executable"].lower() != "beamng.drive.x64.exe"):
            raise ValueError("Recording runtime differs from its Drive launch")
    return receipt, receipt_hash


@dataclass(frozen=True, slots=True, init=False)
class VerifiedVehicleRecording:
    """Scored evidence checked for one dispatched repeat; saved JSON is only a record."""
    path: Path
    sha256: str
    attempt_id: str
    _plan: str

    def __init__(self, path, expected, attempt_id):
        path = Path(path).resolve()
        receipt, pin = checked_record(path, expected, admitting=True)
        if not attempt_id or receipt["spawned"]["job_id"] != attempt_id:
            raise ValueError("Recorded instance differs from the dispatched repeat")
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "sha256", pin)
        object.__setattr__(self, "attempt_id", attempt_id)
        object.__setattr__(self, "_plan", canonical(expected))


def _credit_recording(db, root, job, number, verified):
    if type(verified) is not VerifiedVehicleRecording:
        raise TypeError("Credit a VerifiedVehicleRecording checked by the vehicle job owner")
    root = Path(root).resolve()
    request = execution_request(db, job, "test.run")
    expected = request["plan"]
    if type(number) is not int or not 1 <= number <= expected["repeats"]:
        raise ValueError("Recording is outside the planned repeat count")
    attempt = db.execute("SELECT spawn_job FROM vehicle_attempts WHERE job=? AND number=?", (job, number)).fetchone()
    if (verified._plan != canonical(expected) or not attempt or verified.attempt_id != attempt[0]
            or verified.path != (root / job / f"repeat-{number}" / "run-receipt.json").resolve()):
        raise ValueError("Recording belongs to a different planned repeat")
    receipt, _ = checked_record(verified.path, expected, pinned=verified.sha256, admitting=True)
    if not db.execute("SELECT 1 FROM jobs WHERE id=? AND active=?", (job, number)).fetchone():
        raise ValueError("Recording is not for the active repeat")
    _replay_score(verified.path, receipt, request)
    checked_record(verified.path, expected, pinned=verified.sha256, admitting=True)
    with db:
        inserted = db.execute("""INSERT INTO repeats
            SELECT v.job,v.number,?,? FROM vehicle_attempts v JOIN jobs j ON j.id=v.job
            WHERE v.job=? AND v.number=? AND v.spawn_job=? AND j.state='running' AND j.active=v.number""",
            (str(verified.path.relative_to(root)), verified.sha256, job, number, verified.attempt_id))
        if inserted.rowcount != 1:
            raise ValueError("Recording is not for the active repeat")


def execute_repeats(db, root, job, token):
    request = execution_request(db, job, "test.run")
    folder = root / job
    expected = request["plan"]
    VerifiedVehiclePlan.from_saved(request["package"], expected)
    for number in range(1, expected["repeats"] + 1):
        output = folder / f"repeat-{number}"
        receipt_path = output / "run-receipt.json"
        prior = db.execute("SELECT sha256 FROM repeats WHERE job=? AND number=?", (job, number)).fetchone()
        if prior:
            checked_record(receipt_path, expected, pinned=prior[0])
            continue
        with db:
            db.execute("UPDATE jobs SET active=? WHERE id=?", (number, job))
            if not output.exists():
                db.execute("""INSERT INTO vehicle_attempts VALUES(?,?,?) ON CONFLICT(job, number)
                              DO UPDATE SET spawn_job=excluded.spawn_job""", (job, number, uuid.uuid4().hex))
        attempt = db.execute("SELECT spawn_job FROM vehicle_attempts WHERE job=? AND number=?", (job, number)).fetchone()
        if not receipt_path.exists():
            if token.is_set():
                raise InterruptedError("Cancelled by caller")
            if output.exists():
                raise ValueError("Interrupted repeat has no committed receipt. Inspect its session before resubmitting with a new request ID.")
            with (folder / "executor.log").open("a", encoding="utf-8") as log, redirect_stdout(log):
                record(Path(request["package"]), expected["revision"], expected["scenario"],
                       request["game"], request["profile"], output, cancel=token,
                       startup_timeout=request.get("startupTimeout"), no_ui=expected.get("runtimeMode") == "no_ui",
                       attempt_id=attempt[0])
        if protocol_digest() != expected["implementation"]:
            raise ValueError("Harness implementation changed while recording")
        verified = VerifiedVehicleRecording(receipt_path, expected, attempt[0] if attempt else None)
        _credit_recording(db, root, job, number, verified)


def _job_operation(pin):
    if "operation" not in pin:
        if pin.get("scenario") not in ("acceleration", "settle") or pin.get("protocol") != f"vehicle.{pin['scenario']}/v1":
            raise ValueError("Missing job operation or recognized vehicle protocol")
        return "test.run"
    if pin["operation"] not in ("sweep.run", "build.run"):
        raise ValueError(f"Unknown job operation: {pin['operation']}")
    return pin["operation"]


def execution_request(db, job, operation):
    row = db.execute("SELECT request FROM jobs WHERE id=? AND state='running'", (job,)).fetchone()
    if row is None:
        raise ValueError("Execution requires a running job")
    request = json.loads(row[0])
    if _job_operation(request["plan"]) != operation:
        raise ValueError(f"Stored job does not authorize {operation}")
    return request


def execute(db, root, job):
    state = status(db, job)
    folder = root / job
    with execution_lock(folder) as acquired:
        if not acquired or state["state"] in TERMINAL:
            return status(db, job)
        with db:
            changed = db.execute("UPDATE jobs SET state='running' WHERE id=? AND state IN ('running','queued')", (job,))
        if not changed.rowcount:
            return status(db, job)
        request = json.loads(db.execute("SELECT request FROM jobs WHERE id=?", (job,)).fetchone()[0])
        expected = request["plan"]
        token = Cancellation(db, job, request.get("parentJob"))
        final, reason = "completed", None
        try:
            operation = _job_operation(expected)
            if operation == "sweep.run":
                from sweep_jobs import execute_sweep
                execute_sweep(db, root, job, token)
            elif operation == "build.run":
                from build_jobs import execute_build
                with (folder / "executor.log").open("a", encoding="utf-8") as log, redirect_stdout(log):
                    execute_build(db, folder, token)
            else:
                execute_repeats(db, root, job, token)
        except (Exception, KeyboardInterrupt) as exc:
            final = "cancelled" if token.is_set() or isinstance(exc, KeyboardInterrupt) else "failed"
            reason = str(exc) or final
        with db:
            db.execute("UPDATE jobs SET state=?,reason=?,active=0 WHERE id=?", (final, reason, job))
        return status(db, job)


def result(db, root, job):
    summary = status(db, job)
    operation = _job_operation(summary["plan"])
    if operation == "sweep.run":
        from sweep_jobs import result as sweep_result
        return sweep_result(db, root, summary)
    if operation == "build.run":
        from build_jobs import build_result
        return build_result(db, root, summary)
    rows = []
    # Repeats are append-only. Read the prefix observed with this status, even if a worker advances.
    inventory = db.execute("SELECT number,receipt,sha256 FROM repeats WHERE job=? ORDER BY number LIMIT ?",
                           (job, summary["recordedRepeats"])).fetchall()
    for row in inventory:
        path = root / row["receipt"]
        receipt, _ = checked_record(path, summary["plan"], pinned=row["sha256"])
        repeat = dict(number=row["number"], path=str(path), sha256=row["sha256"], receipt=receipt)
        if "requestedScore" in summary["plan"]:
            score = summary["plan"]["requestedScore"]
            repeat["score"] = (receipt["scenarioStatus"] if score == "scenario" else receipt["checks"][score])
        rows.append(repeat)
    return dict(version=1, **summary, repeats=rows)


def read_job(store, job, *, evidence=False):
    """Read an existing job without modifying or creating its store."""
    root = Path(store).resolve()
    uri = (root / "jobs.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        reply = result(db, root, job) if evidence else status(db, job)
        if reply["plan"].get("operation") == "sweep.run":
            reply["activePoint"] = reply["activeRepeat"]
            reply["children"] = [dict(point=row[0], kind=row[1], jobId=row[2]) for row in
                                 db.execute("SELECT point,kind,child FROM sweep_jobs WHERE job=? ORDER BY point,kind", (job,))]
        log = root / job / "executor.log"
        if log.is_file():
            with log.open("rb") as stream:
                stream.seek(max(0, stream.seek(0, os.SEEK_END) - 65536))
                for line in reversed(stream.read().splitlines()):
                    if line.startswith(b"CAD_PROGRESS "):
                        try:
                            reply["progress"] = json.loads(line[len(b"CAD_PROGRESS "):])
                            break
                        except (ValueError, UnicodeError):
                            continue
        return reply


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="op", required=True)
    for op in ("test.plan","test.run","build.run","sweep.run","job.status","job.cancel","test.result","build.result","sweep.result","_execute"):
        cmd = commands.add_parser(op)
        if op == "test.plan":
            cmd.add_argument("--no-ui", action="store_true")
            cmd.add_argument("--protocol")
            cmd.add_argument("--score")
            cmd.add_argument("--runtime", default="BeamNG.drive")
            cmd.add_argument("package", type=Path)
            cmd.add_argument("--revision", required=True)
            cmd.add_argument("--scenario", default="acceleration")
            cmd.add_argument("--repeats", type=int, default=1)
        else:
            cmd.add_argument("--store", required=True, type=Path)
            if op in ("build.run", "sweep.run"):
                cmd.add_argument("--manifest", type=Path, required=True)
                for name in ("snapshot", "device", "request-id"):
                    cmd.add_argument("--"+name, required=True)
                if op == "sweep.run":
                    cmd.add_argument("--plan", type=Path,
                                     help="Require the exact sweep plan published by experiment.prepare")
                    cmd.add_argument("--package", action="append", type=Path,
                                     help="Reuse an already-built package for each value, in order")
                    cmd.add_argument("--startup-timeout", type=int, help="Seconds allowed for each Drive startup")
                    cmd.add_argument("--values", nargs="+", required=True, type=float)
                    cmd.add_argument("--scenario", choices=["acceleration", "settle"], default="acceleration")
                    cmd.add_argument("--repeats", type=int, default=1)
                    cmd.add_argument("--no-ui", action="store_true")
                    for name in ("game", "profile"):
                        cmd.add_argument("--"+name, type=Path, required=True)
                else:
                    cmd.add_argument("--ratio", required=True, type=float)
                cmd.add_argument("--cgal", type=Path)
                cmd.add_argument("--wait", action="store_true")
            elif op == "test.run":
                cmd.add_argument("--plan", type=Path, required=True)
                for name in ("package", "game", "profile"):
                    cmd.add_argument("--"+name, type=Path, required=True)
                cmd.add_argument("--request-id", required=True)
                cmd.add_argument("--startup-timeout", type=int, help="Seconds allowed for Drive startup")
                cmd.add_argument("--wait", action="store_true")
            else:
                cmd.add_argument("job")
                if op == "_execute":
                    cmd.add_argument("--wait", action="store_true")
    args = parser.parse_args()
    if args.op == "test.plan":
        try:
            return plan(args.package, args.revision, args.scenario, args.repeats, no_ui=args.no_ui,
                        protocol=args.protocol, requested_score=args.score, runtime=args.runtime)
        except (ValueError, KeyError, OSError) as exc:
            return dict(state="blocked", requiredOperation="test.plan", revision=args.revision, error=str(exc))
    root = args.store.resolve()
    if args.op in ("job.status","test.result","build.result","sweep.result"):
        state = read_job(root, args.job, evidence=args.op != "job.status")
        expected_result = {"build.run":"build.result","sweep.run":"sweep.result"}.get(state["plan"].get("operation"),"test.result")
        if args.op not in ("job.status", expected_result):
            raise ValueError("Requested result operation differs from job type")
        return state
    prepared_sweep = None
    if args.op == "sweep.run" and args.plan is not None:
        from sweep_jobs import PreparedSweep
        expected = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        prepared_sweep = PreparedSweep.from_saved(args, expected)
    with closing(connect(root)) as db:
        if args.op == "test.run":
            expected = json.loads(args.plan.read_text(encoding="utf-8-sig"))
            job = submit_saved_vehicle(db, args.request_id, args.package, expected, game=args.game,
                                       profile=args.profile, startup_timeout=args.startup_timeout)
        elif args.op == "build.run":
            from build_jobs import PreparedBuild
            request = PreparedBuild(args.manifest, args.snapshot, args.device, args.ratio, args.cgal)
        elif args.op == "sweep.run":
            from sweep_jobs import PreparedSweep
            request = prepared_sweep if prepared_sweep is not None else PreparedSweep(args)
        if args.op in ("test.run", "build.run", "sweep.run"):
            if args.op != "test.run":
                job = submit_prepared_job(db, args.request_id, request)
            state = status(db, job)
            if state["state"] not in TERMINAL:
                folder = root / job
                folder.mkdir(exist_ok=True)
                flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                with (folder / "worker.log").open("ab") as log:
                    worker = subprocess.Popen([sys.executable, "-B", __file__, "_execute", job, "--store", str(root),
                                               *(["--wait"] if args.wait else [])],
                                              stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                              creationflags=flags, start_new_session=os.name != "nt")
                if args.wait:
                    if worker.wait() and status(db, job)["state"] not in TERMINAL:
                        raise RuntimeError("Executor stopped. Reissue the submitted request to reconcile its receipts.")
            return status(db, job)
        if args.op == "_execute":
            state = execute(db, root, args.job)
            while args.wait and state["state"] not in TERMINAL:
                time.sleep(.5)
                state = execute(db, root, args.job)
            return state
        if args.op == "job.cancel":
            return cancel(db, args.job)
        raise ValueError("Unknown job operation")


if __name__ == "__main__":
    try:
        response = main()
        print(json.dumps(response, allow_nan=False))
        sys.exit(1 if response.get("state") in {"failed","cancelled","blocked"} else 0)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        print(json.dumps({"error": str(error)}))
        sys.exit(2)
