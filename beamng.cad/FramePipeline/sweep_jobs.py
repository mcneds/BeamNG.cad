"""Compose pinned reduction builds and vehicle tests for an ordered parameter sweep."""
import math
import platform
from pathlib import Path
import time

from build_jobs import build_request, build_result, verify_package


def request(args):
    import numpy
    from harness_jobs import protocol_digest
    if args.repeats < 1 or any(not math.isfinite(r) or r <= 0 for r in args.values):
        raise ValueError("Select positive finite final-drive ratios and a positive repeat count")
    first = build_request(args.manifest, args.snapshot, args.device, args.values[0], args.cgal)
    pin = first["plan"]
    del pin["requestedRatio"]
    pin.update(operation="sweep.run", parameter="finalDriveRatio", values=args.values, scenario=args.scenario,
               repeats=args.repeats, noUI=args.no_ui, implementation=protocol_digest(),
               scorerEnvironment={"python": platform.python_version(), "numpy": numpy.__version__})
    if args.package:
        if len(args.package) != len(args.values):
            raise ValueError("Select exactly one package per sweep value")
        packages = []
        for directory, ratio in zip(args.package, args.values):
            receipt = verify_package(directory, dict(pin, requestedRatio=ratio))
            packages.append(dict(package=str(directory.resolve()), revision=receipt["revision"], zipSha256=receipt["zipSha256"]))
        pin["packages"] = packages
    if args.startup_timeout is not None:
        if args.startup_timeout < 1:
            raise ValueError("Startup timeout must be positive")
        first["startupTimeout"] = args.startup_timeout
    return dict(first, game=str(args.game.resolve()), profile=str(args.profile.resolve()))


def execute_sweep(db, root, job, submitted, token):
    from harness_jobs import TERMINAL, execute, plan, submit
    pin = submitted["plan"]

    def child(index, kind, payload):
        if token.is_set():
            raise InterruptedError("Sweep cancelled")
        child_id = submit(db, f"sweep:{job}:{index}:{kind}", dict(payload, parentJob=job))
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
            selected = pin["packages"][index-1]
            package = selected["package"]
            original = verify_package(Path(package), dict(pin, requestedRatio=value))
            if any(original[key] != selected[key] for key in ("revision","zipSha256")):
                raise ValueError("Selected sweep package changed")
        else:
            build = build_request(submitted["manifest"], pin["snapshot"], pin["deviceId"], value, submitted["cgal"])
            receipt = build_result(db, root, child(index, "build", build))
            package, original = receipt["package"], receipt["build"]
        test = plan(package, original["revision"], pin["scenario"], pin["repeats"], no_ui=pin["noUI"])
        if any(test[key] != pin[key] for key in ("implementation", "scorerEnvironment")):
            raise ValueError("Sweep protocol or scorer environment changed after submission")
        test_request = dict(plan=test, package=package, game=submitted["game"], profile=submitted["profile"])
        if "startupTimeout" in submitted:
            test_request["startupTimeout"] = submitted["startupTimeout"]
        child(index, "test", test_request)


def result(db, root, summary):
    from harness_jobs import result as child_result
    points = [dict(value=v) for v in summary["plan"]["values"]]
    for point, selected in zip(points,summary["plan"].get("packages", [])):
        point["selectedPackage"] = selected
    for index, kind, child_id in db.execute("SELECT point,kind,child FROM sweep_jobs WHERE job=?", (summary["jobId"],)):
        points[index - 1][kind] = child_result(db, root, child_id)
    return dict(version=1, **summary, points=points)
