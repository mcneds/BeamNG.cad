"""Run the synthetic CSV/MCAP, comparison, replay and sweep example through public operations.

Use --mcp to run the same workflow through the existing stdio server. All inputs
are checked-in synthetic fixtures; neither path starts CAD, simulation or jobs.
"""
import argparse
import asyncio
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.api_campaign.offline_experiments import dispatch, read_json

EXAMPLE = ROOT / "examples/offline-experiments"
TOOLS = {"recording.importTelemetry": "beamng_import_telemetry", "recording.compare": "beamng_compare_recordings",
         "experiment.prepare": "beamng_prepare_experiment", "recording.prepareReplay": "beamng_prepare_replay"}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def fixture_mcap(path):
    """Publish the same synthetic numeric rows using MCAP's JSON message encoding."""
    from mcap.writer import Writer
    rows = list(csv.DictReader((EXAMPLE / "candidate.csv").open(encoding="utf-8")))
    schema = {"type": "object", "properties": {key: {"type": "number"} for key in rows[0]}, "required": list(rows[0])}
    with path.open("xb") as stream:
        writer = Writer(stream)
        writer.start(profile="", library="beamng.cad synthetic offline example")
        schema_id = writer.register_schema(name="beamng.cad.SyntheticVehicle", encoding="jsonschema", data=json.dumps(schema).encode())
        channel = writer.register_channel(topic="/vehicle", message_encoding="json", schema_id=schema_id)
        for row in rows:
            stamp = int(row["time_ms"]) * 1_000_000
            data = {key: float(value) for key, value in row.items()}
            writer.add_message(channel_id=channel, log_time=stamp, publish_time=stamp, data=json.dumps(data).encode())
        writer.finish()


def vehicle_spec(capture_path, package):
    """Select a completed capture build; experiment.prepare verifies its pins."""
    capture_path, package = Path(capture_path).resolve(), Path(package).resolve()
    captured = read_json(capture_path)
    built = read_json(package / "capture-build.json")
    return dict(format="beamng.cad.experiment", version=1, name="Synthetic benchmark revision",
                capture=dict(manifest=str(capture_path), projectId=captured["projectId"],
                             configuration=captured["configuration"], snapshot=built["snapshot"]),
                scenario=dict(name="acceleration", protocol="vehicle.acceleration/v1", repeats=1,
                              runtime="BeamNG.drive", noUI=True),
                vehicle=dict(package=str(package), revision=built["revision"]))


async def workflow(output, call, vehicle=None):
    mapping = read_json(EXAMPLE / "candidate-mapping.json")
    reference_mapping = read_json(EXAMPLE / "reference-mapping.json")
    experiment_spec = read_json(EXAMPLE / "experiment.json")
    selected = None
    if vehicle is not None:
        # A real package association does not make these illustrative signals a
        # simulation of that vehicle. Keep both facts in the saved provenance.
        selected = await call("experiment.prepare", vehicle, output=output / "vehicle")
        for item in (mapping, reference_mapping):
            item["association"] = selected["association"]
            item["provenance"].setdefault("limitations", []).append(
                "Analytic signal fixture associated with a package; not measured or simulated vehicle behavior")
        experiment_spec["capture"] = vehicle["capture"]
        experiment_spec["sweep"]["deviceId"] = selected["request"]["plan"]["deviceId"]
        write_json(output / "vehicle-spec.json", vehicle)
    write_json(output / "candidate-mapping.json", mapping)
    write_json(output / "reference-mapping.json", reference_mapping)
    await call("recording.importTelemetry", mapping, source=EXAMPLE / "candidate.csv", output=output / "candidate-csv")
    mcap_path = output / "candidate.mcap"
    fixture_mcap(mcap_path)
    mcap_mapping = deepcopy(mapping)
    mcap_mapping.update(format="mcap-json", topic="/vehicle", time={"field": "log_time", "unit": "ns"})
    write_json(output / "mcap-mapping.json", mcap_mapping)
    await call("recording.importTelemetry", mcap_mapping, source=mcap_path, output=output / "candidate-mcap")
    await call("recording.importTelemetry", reference_mapping, source=EXAMPLE / "reference.csv", output=output / "reference")

    def recording(folder):
        return dict(recording=folder, receiptSha256=hashlib.sha256((output / folder / "reduction.json").read_bytes()).hexdigest(),
                    association=mapping["association"])

    comparison = dict(version=1, candidate=recording("candidate-mcap"), reference=recording("reference"),
                      channels={"speed_m_s": dict(unit="m/s", rmsTolerance=.21, peakTolerance=.21)},
                      alignment=dict(referenceOffset_s=.5, maxInterpolationGap_s=.3))
    equivalent = deepcopy(comparison)
    equivalent["reference"] = recording("candidate-csv")
    equivalent["alignment"]["referenceOffset_s"] = 0
    equivalent["alignment"]["maxInterpolationGap_s"] = .6
    equivalent["channels"]["speed_m_s"].update(rmsTolerance=0, peakTolerance=0)
    format_check = await call("recording.compare", equivalent, base_dir=output)
    if not format_check["numericalAgreement"]:
        raise AssertionError("CSV and MCAP imports disagree")
    write_json(output / "comparison-spec.json", comparison)
    report = await call("recording.compare", comparison, base_dir=output, output=output / "comparison")
    # The independent fixture has +0.2 m/s error over four samples when shifted
    # +0.5 s; without the shift its bias is -0.8 m/s.
    for metric in ("bias", "rms", "peak"):
        if abs(report["errors"]["speed_m_s"][metric] - .2) > 1e-12:
            raise AssertionError("Unexpected aligned analytic error: " + metric)
    unaligned = deepcopy(comparison); unaligned["alignment"]["referenceOffset_s"] = 0
    wrong_clock = await call("recording.compare", unaligned, base_dir=output)
    if abs(wrong_clock["errors"]["speed_m_s"]["bias"] + .8) > 1e-12 or wrong_clock["numericalAgreement"]:
        raise AssertionError("Known unaligned error was hidden")
    if report["physicalValidation"] != "not_assessed" or report["qualificationStatus"] != "not_qualified":
        raise AssertionError("Synthetic agreement acquired physical qualification")
    replay = dict(format="beamng.cad.replay-request", version=1,
                  recording=dict(path="candidate-mcap", receiptSha256=recording("candidate-mcap")["receiptSha256"]),
                  association=mapping["association"], controls=["steer", "throttle", "brake"],
                  units=dict(t="s", steer="1", throttle="1", brake="1"))
    write_json(output / "replay-spec.json", replay)
    controls = await call("recording.prepareReplay", replay, base_dir=output, output=output / "replay")
    experiment = await call("experiment.prepare", experiment_spec,
                            base_dir=EXAMPLE, output=output / "experiment")
    if controls["nativeReplay"]["status"] != "unsupported" or experiment["submitted"]:
        raise AssertionError("Offline preparation attempted native execution")
    summary = dict(alignedBiasMps=report["errors"]["speed_m_s"]["bias"],
                   alignedRmsMps=report["errors"]["speed_m_s"]["rms"], unalignedBiasMps=wrong_clock["errors"]["speed_m_s"]["bias"],
                   referenceOffsetSeconds=.5, comparedSamples=report["alignment"]["samples"],
                   replaySamples=controls["sampleCount"], sweepValues=experiment["request"]["plan"]["values"],
                   csvMcapRmsMps=format_check["errors"]["speed_m_s"]["rms"],
                   submittedJobs=False, nativeReplay="unsupported", physicalValidation="not_assessed")
    if selected is not None:
        summary["vehicle"] = dict(association=selected["association"],
                                  zipSha256=selected["request"]["plan"]["zipSha256"],
                                  experimentId=selected["experimentId"],
                                  qualificationStatus=selected["qualificationStatus"])
    write_json(output / "summary.json", summary)
    return summary


async def run(output, use_mcp=False, *, capture_path=None, package=None):
    if (capture_path is None) != (package is None):
        raise ValueError("Select both --capture and --package for the vehicle benchmark example")
    vehicle = vehicle_spec(capture_path, package) if capture_path is not None else None
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a fresh example output directory")
    output.mkdir(parents=True)
    if not use_mcp:
        async def local(operation, spec, **options):
            return dispatch(operation, spec, **options)
        return await workflow(output, local, vehicle)
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=sys.executable,
                                   args=["-B", str(Path(__file__).with_name("harness_mcp.py")), "--offline"])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            inventory = await session.list_tools()
            if {tool.name for tool in inventory.tools} != set(TOOLS.values()):
                raise AssertionError("Offline MCP exposed an unexpected operation")
            async def remote(operation, spec, **options):
                arguments = {key: str(value) for key, value in options.items()}
                arguments["mapping" if operation == "recording.importTelemetry" else "spec"] = spec
                reply = await session.call_tool(TOOLS[operation], arguments)
                if reply.isError:
                    raise ValueError(reply.content[0].text)
                return reply.structuredContent if reply.structuredContent is not None else json.loads(reply.content[0].text)
            return await workflow(output, remote, vehicle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mcp", action="store_true", help="Exercise all four tools through a real MCP stdio session")
    parser.add_argument("--capture", type=Path, help="Use a complete synthetic capture with --package")
    parser.add_argument("--package", type=Path, help="Completed API capture build to verify and associate with the signals")
    args = parser.parse_args()
    if (args.capture is None) != (args.package is None):
        parser.error("Select both --capture and --package")
    print(json.dumps(asyncio.run(run(args.output.resolve(), args.mcp,
                                    capture_path=args.capture, package=args.package)), indent=2))
