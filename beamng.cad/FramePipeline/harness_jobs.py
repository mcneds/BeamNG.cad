"""Plan, submit and retrieve revision-pinned harness jobs in a local job store."""
import argparse
from contextlib import closing, contextmanager, redirect_stdout
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from capture_manifest import digest
from runtime_record import inspect_revision, record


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
    result = dict(version=version, scoreLimits=SCENARIO_LIMITS[scenario], protocol=f"vehicle.{scenario}/v1", runtime="BeamNG.drive", scenario=scenario,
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


def submit(db, request_id, request):
    if not request_id.strip():
        raise ValueError("Supply a nonempty caller request ID")
    job = hashlib.sha256(request_id.encode()).hexdigest()
    data = canonical(request)
    with db:
        db.execute("INSERT OR IGNORE INTO jobs(id,request) VALUES(?,?)", (job, data))
        existing, = db.execute("SELECT request FROM jobs WHERE id=?", (job,)).fetchone()
        if existing != data:
            raise ValueError("Request ID already identifies different inputs")
    return job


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
    receipt = json.loads(path.read_bytes())
    observed = receipt.get("observed", {})
    spawn = receipt.get("spawned", {})
    if receipt.get("recordingCompleted") is not True or receipt.get("recordingStatus") != "completed":
        raise ValueError(receipt.get("reason") or "Recording incomplete")
    if receipt.get("scenarioStatus") not in ("passed", "failed"):
        raise ValueError("Recording scenario status is invalid")
    if "runtimeMode" in expected and receipt.get("runtime", {}).get("mode") != expected["runtimeMode"]:
        raise ValueError("Recording runtime mode differs from plan")
    score = expected.get("requestedScore", "scenario")
    if score != "scenario" and type(receipt.get("checks", {}).get(score)) is not bool:
        raise ValueError("Recording omitted the requested score: " + score)
    if (receipt["requestedRevision"] != expected["revision"] or receipt["snapshot"] != expected["snapshot"]
            or receipt["zipSha256"] != expected["zipSha256"] or receipt["scenario"] != expected["scenario"]
            or any(observed.get(key) != expected[key] for key in ("revision","deviceId","runtimeDevice","effectiveRatio"))
            or type(observed.get("vehicleId")) is not int or observed["vehicleId"] != spawn.get("vehicleId")
            or not spawn.get("job_id") or not spawn.get("session_id")):
        raise ValueError("Recording identity differs from plan")
    telemetry = (path.parent / receipt["telemetry"]).resolve()
    if not telemetry.is_relative_to(path.parent.resolve()) or digest(telemetry) != receipt["telemetrySha256"]:
        raise ValueError("Recording telemetry differs from receipt")
    return receipt


def execute_repeats(db, root, job, folder, request, token):
    expected = request["plan"]
    actual = plan(request["package"], expected["revision"], expected["scenario"], expected["repeats"],
                  version=expected["version"], no_ui=expected.get("runtimeMode") == "no_ui",
                  protocol=expected["protocol"], runtime=expected["runtime"], requested_score=expected.get("requestedScore"))
    if expected.get("scorerEnvironment") != actual.get("scorerEnvironment"):
        raise ValueError(f"Use the pinned scorer environment {expected.get('scorerEnvironment')}. "
                         f"This executor has {actual.get('scorerEnvironment')}.")
    if actual != expected:
        raise ValueError("Pinned package or harness changed since planning")
    for number in range(1, expected["repeats"] + 1):
        output = folder / f"repeat-{number}"
        receipt_path = output / "run-receipt.json"
        prior = db.execute("SELECT sha256 FROM repeats WHERE job=? AND number=?", (job, number)).fetchone()
        if prior:
            if digest(receipt_path) != prior[0]:
                raise ValueError("Previously recorded receipt changed")
            checked_receipt(receipt_path, expected)
            continue
        with db:
            db.execute("UPDATE jobs SET active=? WHERE id=?", (number, job))
        if not receipt_path.exists():
            if token.is_set():
                raise InterruptedError("Cancelled by caller")
            if output.exists():
                raise ValueError("Interrupted repeat has no committed receipt. Inspect its session before resubmitting with a new request ID.")
            with (folder / "executor.log").open("a", encoding="utf-8") as log, redirect_stdout(log):
                record(Path(request["package"]), expected["revision"], expected["scenario"],
                       request["game"], request["profile"], output, cancel=token,
                       startup_timeout=request.get("startupTimeout"), no_ui=expected.get("runtimeMode") == "no_ui")
        if protocol_digest() != expected["implementation"]:
            raise ValueError("Harness implementation changed while recording")
        checked_receipt(receipt_path, expected)
        with db:
            db.execute("INSERT INTO repeats VALUES(?,?,?,?)", (job, number, str(receipt_path.relative_to(root)), digest(receipt_path)))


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
            if expected.get("operation") == "sweep.run":
                from sweep_jobs import execute_sweep
                execute_sweep(db, root, job, request, token)
            elif expected.get("operation") == "build.run":
                from build_jobs import execute_build
                with (folder / "executor.log").open("a", encoding="utf-8") as log, redirect_stdout(log):
                    execute_build(db, folder, request, token)
            else:
                execute_repeats(db, root, job, folder, request, token)
        except (Exception, KeyboardInterrupt) as exc:
            final = "cancelled" if token.is_set() or isinstance(exc, KeyboardInterrupt) else "failed"
            reason = str(exc) or final
        with db:
            db.execute("UPDATE jobs SET state=?,reason=?,active=0 WHERE id=?", (final, reason, job))
        return status(db, job)


def result(db, root, job):
    summary = status(db, job)
    if summary["plan"].get("operation") == "sweep.run":
        from sweep_jobs import result as sweep_result
        return sweep_result(db, root, summary)
    if summary["plan"].get("operation") == "build.run":
        from build_jobs import build_result
        return build_result(db, root, summary)
    rows = []
    # Repeats are append-only. Read the prefix observed with this status, even if a worker advances.
    inventory = db.execute("SELECT number,receipt,sha256 FROM repeats WHERE job=? ORDER BY number LIMIT ?",
                           (job, summary["recordedRepeats"])).fetchall()
    for row in inventory:
        path = root / row["receipt"]
        if digest(path) != row["sha256"]:
            raise ValueError("Recorded receipt changed")
        receipt = checked_receipt(path, summary["plan"])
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
    with closing(connect(root)) as db:
        if args.op == "test.run":
            expected = json.loads(args.plan.read_text(encoding="utf-8-sig"))
            if (not isinstance(expected, dict) or expected.get("version") not in (1, 2)
                    or expected.get("protocol") not in (PROTOCOL, "vehicle.settle/v1")):
                raise ValueError("Supply a supported vehicle plan from test.plan")
            if expected["version"] == 2 and not expected.get("scorerEnvironment"):
                raise ValueError("Missing scorer environment in version 2 plan")
            for key in ("revision","zipSha256","scenario","snapshot","implementation","repeats","deviceId","runtimeDevice","effectiveRatio"):
                if key not in expected:
                    raise ValueError("Incomplete test plan: " + key)
            request = {name:str(getattr(args,name).resolve()) for name in ("package","game","profile")}
            if args.startup_timeout is not None:
                if args.startup_timeout < 1:
                    raise ValueError("Startup timeout must be positive")
                request["startupTimeout"] = args.startup_timeout
            request["plan"] = expected
        elif args.op == "build.run":
            from build_jobs import build_request
            request = build_request(args.manifest, args.snapshot, args.device, args.ratio, args.cgal)
        elif args.op == "sweep.run":
            from sweep_jobs import request as sweep_request
            request = sweep_request(args)
        if args.op in ("test.run", "build.run", "sweep.run"):
            job = submit(db, args.request_id, request)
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
