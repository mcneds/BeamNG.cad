"""Compose pinned reduction builds and vehicle tests for an ordered parameter sweep."""
from dataclasses import dataclass
from decimal import Decimal
import json
import math
import platform
from pathlib import Path
import time

from build_jobs import PreparedBuild, build_result, verify_package


def _check_values(values, repeats):
    if type(repeats) is not int or repeats < 1 or not values or any(
            type(r) not in (float, int) or not math.isfinite(r) or r <= 0 for r in values):
        raise ValueError("Select positive finite final-drive ratios and a positive repeat count")


def plan_sweep(manifest, snapshot, device, values, scenario="acceleration", repeats=1, *,
               no_ui=False, cgal=None, packages=None):
    """Pin a sweep using saved inputs, before a game or profile is selected."""
    import numpy
    from harness_jobs import protocol_digest
    _check_values(values, repeats)
    if scenario not in ("acceleration", "settle"):
        raise ValueError("Select the acceleration or settle scenario")
    if type(no_ui) is not bool:
        raise ValueError("Select a boolean no-UI setting")
    first = json.loads(PreparedBuild(manifest, snapshot, device, values[0], cgal).payload)
    pin = first["plan"]
    del pin["requestedRatio"]
    pin.update(operation="sweep.run", parameter="finalDriveRatio", values=list(values), scenario=scenario,
               repeats=repeats, noUI=no_ui, implementation=protocol_digest(),
               scorerEnvironment={"python": platform.python_version(), "numpy": numpy.__version__})
    if packages:
        if len(packages) != len(values):
            raise ValueError("Select exactly one package per sweep value")
        selected = []
        for directory, ratio in zip(packages, values):
            directory = Path(directory)
            receipt = verify_package(directory, dict(pin, requestedRatio=ratio))
            selected.append(dict(package=str(directory.resolve()), revision=receipt["revision"], zipSha256=receipt["zipSha256"]))
        pin["packages"] = selected
    return first


@dataclass(frozen=True, slots=True, init=False)
class PreparedSweep:
    """Pins the ordered overrides, runtime and optional prebuilt packages as one request."""
    payload: str

    def __init__(self, args):
        _check_values(args.values, args.repeats)
        first = plan_sweep(args.manifest, args.snapshot, args.device, args.values, args.scenario,
                           args.repeats, no_ui=args.no_ui, cgal=args.cgal, packages=args.package)
        if args.startup_timeout is not None:
            if type(args.startup_timeout) is not int or args.startup_timeout < 1:
                raise ValueError("Startup timeout must be positive")
            first["startupTimeout"] = args.startup_timeout
        first.update(game=str(args.game.resolve()), profile=str(args.profile.resolve()))
        object.__setattr__(self, "payload", json.dumps(first, allow_nan=False))

    @classmethod
    def from_saved(cls, args, saved_plan):
        """Revalidate a prepared sweep before a caller creates or changes a job store."""
        from harness_jobs import canonical
        if not isinstance(saved_plan, dict):
            raise ValueError("Supply the pinned sweep plan from experiment.prepare")
        actual = cls(args)
        request = json.loads(actual.payload)
        submitted = canonical(saved_plan)
        if submitted != canonical(request["plan"]):
            # MATLAB and JSON clients can represent the same ratio as 7 or 7.0.
            # Tag numeric tokens so booleans remain distinct from JSON numbers.
            def numbers(raw):
                return json.loads(raw, parse_int=lambda value: ("number", Decimal(value)),
                                  parse_float=lambda value: ("number", Decimal(value)))
            if numbers(submitted) != numbers(canonical(request["plan"])):
                raise ValueError("Pinned sweep inputs or implementation changed since planning")
        if not request["plan"].get("packages"):
            from capture_manifest import verify
            verify(request["manifest"], request["plan"]["snapshot"])
        request["plan"] = json.loads(submitted)
        object.__setattr__(actual, "payload", json.dumps(request, allow_nan=False))
        return actual


def selected_package(pin, index):
    selected = pin["packages"][index]
    package = selected["package"]
    original = verify_package(Path(package), dict(pin, requestedRatio=pin["values"][index]))
    if any(original[key] != selected[key] for key in ("revision", "zipSha256")):
        raise ValueError("Selected sweep package changed")
    return package, original


def execute_sweep(db, root, job, token):
    from harness_jobs import TERMINAL, execute, execution_request, VerifiedVehiclePlan, submit_prepared_job, submit_vehicle
    submitted = execution_request(db, job, "sweep.run")
    pin = submitted["plan"]

    def child(index, kind, submit_child):
        if token.is_set():
            raise InterruptedError("Sweep cancelled")
        child_id = submit_child(f"sweep:{job}:{index}:{kind}")
        with db:
            db.execute("INSERT OR IGNORE INTO sweep_jobs VALUES(?,?,?,?)", (job, index, kind, child_id))
        while True:
            state = execute(db, root, child_id)
            if state["state"] in TERMINAL:
                if state["state"] != "completed":
                    raise ValueError(f"{kind} at point {index}: {state['reason'] or state['state']}")
                return state
            time.sleep(.5)

    for index, value in enumerate(pin["values"], start=1):
        with db:
            db.execute("UPDATE jobs SET active=? WHERE id=?", (index, job))
        if "packages" in pin:
            package, original = selected_package(pin, index - 1)
        else:
            build = PreparedBuild(submitted["manifest"], pin["snapshot"], pin["deviceId"], value, submitted["cgal"])
            state = child(index, "build", lambda key: submit_prepared_job(db, key, build, parent_job=job))
            receipt = build_result(db, root, state)
            package, original = receipt["package"], receipt["build"]
        verified = VerifiedVehiclePlan(package, original["revision"], pin["scenario"], pin["repeats"], no_ui=pin["noUI"])
        test = verified.as_dict()
        if any(test[key] != pin[key] for key in ("implementation", "scorerEnvironment")):
            raise ValueError("Sweep protocol or scorer environment changed after submission")
        child(index, "test", lambda key: submit_vehicle(
            db, key, verified, game=submitted["game"], profile=submitted["profile"],
            startup_timeout=submitted.get("startupTimeout"), parent_job=job))


def result(db, root, summary):
    from harness_jobs import result as child_result
    points = [dict(value=v) for v in summary["plan"]["values"]]
    for point, selected in zip(points,summary["plan"].get("packages", [])):
        point["selectedPackage"] = selected
    for index, kind, child_id in db.execute("SELECT point,kind,child FROM sweep_jobs WHERE job=?", (summary["jobId"],)):
        points[index - 1][kind] = child_result(db, root, child_id)
    return dict(version=1, **summary, points=points)
