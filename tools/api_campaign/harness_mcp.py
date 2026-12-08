"""Expose offline experiment tools and configured harness jobs over the existing MCP stdio server."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from mcp.server.fastmcp import FastMCP


def create_server(store=None, executor=None, game=None, profile=None, cgal=None):
    sys.path.insert(0,str(Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline"))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from harness_jobs import read_job
    if executor and store is None:
        raise ValueError("Job execution requires a configured store")
    if store is not None and not executor and not (store / "jobs.sqlite3").is_file():
        raise ValueError("Select an existing harness job store")
    server = FastMCP("beamng_harness_mcp")

    if store is not None:
        def query(operation, job):
            if not re.fullmatch("[0-9a-f]{64}", job):
                raise ValueError("Supply the job ID returned by test.run")
            return read_job(store,job,evidence=operation == "test.result")

        @server.tool()
        def beamng_job_status(job_id: str) -> dict:
            """Read the submitted plan, phase, active repeat and recording count for a test job."""
            return query("job.status", job_id)

        @server.tool()
        def beamng_test_result(job_id: str) -> dict:
            """Verify and return each recorded revision, effective settings, telemetry reference and scenario score."""
            result = query("test.result", job_id)
            if "build" in result or "points" in result:
                raise ValueError("Select a test job")
            return result

        @server.tool()
        def beamng_sweep_result(job_id: str) -> dict:
            """Retrieve the build and test receipts for each submitted parameter value."""
            result = query("test.result", job_id)
            if "points" not in result:
                raise ValueError("Select a sweep job")
            return result

        @server.tool()
        def beamng_build_result(job_id: str) -> dict:
            """Verify the published ZIP and retrieve the original build receipt."""
            result = query("test.result", job_id)
            if "build" not in result:
                raise ValueError("Select a build job")
            return result

    if executor:
        store.mkdir(parents=True, exist_ok=True)
        cli = Path(__file__).resolve().parents[2] / "beamng.cad/FramePipeline/harness_jobs.py"

        def invoke(*args):
            process = subprocess.run([executor, "-B", cli, *args], stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True)
            if not process.stdout.strip():
                raise RuntimeError(process.stderr.strip() or "The job CLI produced no response")
            return json.loads(process.stdout)

        @server.tool()
        def beamng_build_run(manifest: str, snapshot: str, device: str, ratio: float, request_id: str) -> dict:
            """Submit an offline reduction build from an exact CAD snapshot."""
            options = ["--cgal", cgal] if cgal else []
            return invoke("build.run", "--store", store, "--manifest", manifest, "--snapshot", snapshot,
                          "--device", device, "--ratio", str(ratio), "--request-id", request_id, *options)

        @server.tool()
        def beamng_job_cancel(job_id: str) -> dict:
            """Cancel the specified build or test and preserve its committed evidence."""
            return invoke("job.cancel", job_id, "--store", store)

        @server.tool()
        def beamng_test_plan(package: str, revision: str, scenario: str, repeats: int = 1, no_ui: bool = False,
                             protocol: str | None = None, score: str | None = None, runtime: str = "BeamNG.drive") -> dict:
            """Verify a package and pin the requested vehicle test and scorer."""
            return invoke("test.plan", package, "--revision", revision, "--scenario", scenario, "--repeats", str(repeats),
                          "--runtime", runtime, *(["--protocol", protocol] if protocol else []),
                          *(["--score", score] if score else []), *(["--no-ui"] if no_ui else []))

        if game and profile:
            @server.tool()
            def beamng_sweep_run(manifest: str, snapshot: str, device: str, values: list[float],
                                 scenario: str, request_id: str, repeats: int = 1, no_ui: bool = False,
                                 packages: list[str] | None = None, startup_timeout: int | None = None,
                                 plan: dict | None = None) -> dict:
                """Build and test each explicit final-drive ratio using the configured runtime."""
                arguments = ["sweep.run", "--store", store, "--game", game, "--profile", profile,
                             "--manifest", manifest, "--snapshot", snapshot, "--device", device, "--values",
                             *map(str, values), "--repeats", str(repeats), "--scenario", scenario, "--request-id", request_id,
                             *(["--cgal", cgal] if cgal else []), *(["--no-ui"] if no_ui else []),
                             *(word for package in packages or [] for word in ("--package", package)),
                             *(["--startup-timeout", str(startup_timeout)] if startup_timeout is not None else [])]
                if plan is None:
                    return invoke(*arguments)
                with tempfile.TemporaryDirectory(dir=store) as tmp:
                    path = Path(tmp) / "plan.json"
                    path.write_text(json.dumps(plan, allow_nan=False), encoding="utf-8")
                    return invoke(*arguments, "--plan", path)

            @server.tool()
            def beamng_test_run(package: str, plan: dict, request_id: str, startup_timeout: int | None = None) -> dict:
                """Submit a pinned plan to the configured game and owned profile."""
                with tempfile.TemporaryDirectory(dir=store) as tmp:
                    path = Path(tmp) / "plan.json"
                    path.write_text(json.dumps(plan, allow_nan=False), encoding="utf-8")
                    return invoke("test.run", "--store", store, "--plan", path, "--package", package,
                                  "--game", game, "--profile", profile, "--request-id", request_id,
                                  *(["--startup-timeout", str(startup_timeout)] if startup_timeout is not None else []))

    from tools.api_campaign.offline_experiments import dispatch

    @server.tool()
    def beamng_import_telemetry(source: str, mapping: dict, output: str) -> dict:
        """Import CSV or MCAP JSON into pinned named channels with explicit units and conventions."""
        return dispatch("recording.importTelemetry", mapping, source=source, output=output)

    @server.tool()
    def beamng_compare_recordings(spec: dict, output: str | None = None, base_dir: str | None = None) -> dict:
        """Compare pinned responses with an explicit clock offset; report numerical agreement without qualification."""
        return dispatch("recording.compare", spec, output=output, base_dir=base_dir)

    @server.tool()
    def beamng_prepare_experiment(spec: dict, output: str | None = None, base_dir: str | None = None) -> dict:
        """Validate and prepare existing scenario or final-drive sweep job inputs without submitting jobs."""
        return dispatch("experiment.prepare", spec, output=output, base_dir=base_dir)

    @server.tool()
    def beamng_prepare_replay(spec: dict, output: str | None = None, base_dir: str | None = None) -> dict:
        """Prepare pinned normalized recorded controls; native replay execution remains unsupported."""
        return dispatch("recording.prepareReplay", spec, output=output, base_dir=base_dir)

    return server


def serve(store=None, executor=None, game=None, profile=None, cgal=None):
    create_server(store, executor, game, profile, cgal).run(transport="stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--store", type=Path)
    mode.add_argument("--offline", action="store_true", help="Expose offline tools without a job store or executor")
    parser.add_argument("--executor-python", type=Path, help="Calibration interpreter for submitting jobs")
    parser.add_argument("--game", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--cgal", type=Path)
    args = parser.parse_args()
    if bool(args.game) != bool(args.profile):
        parser.error("Supply --game and --profile together")
    if args.offline and any((args.executor_python, args.game, args.profile, args.cgal)):
        parser.error("--offline does not accept execution settings")
    serve(args.store.resolve() if args.store else None, args.executor_python, args.game, args.profile, args.cgal)
