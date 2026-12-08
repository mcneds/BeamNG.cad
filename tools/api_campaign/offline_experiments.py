"""Public JSON operations for offline telemetry import, comparison and experiment preparation."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "beamng.cad/FramePipeline"))
sys.path.insert(0, str(ROOT))


def read_json(path):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError("Duplicate JSON field: " + key)
            value[key] = item
        return value

    def invalid(value):
        raise ValueError("Nonfinite JSON value: " + value)

    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=pairs, parse_constant=invalid)


def dispatch(operation, spec, *, output=None, base_dir=None, source=None):
    """Use the same owner functions from CLI, MCP and external language clients."""
    if operation == "recording.importTelemetry":
        from telemetry_import import import_recording
        if source is None or output is None:
            raise ValueError("Telemetry import requires source and fresh output paths")
        return import_recording(source, spec, output)
    if source is not None:
        raise ValueError("Only telemetry import accepts a source path")
    if operation == "recording.compare":
        from tools.api_campaign.recording_compare import compare_recordings
        return compare_recordings(spec, output=output, base_dir=base_dir)
    if operation in ("experiment.prepare", "recording.prepareReplay"):
        from experiment_authoring import prepare_experiment, prepare_replay
        prepare = prepare_experiment if operation == "experiment.prepare" else prepare_replay
        return prepare(spec, output=output, base_dir=base_dir)
    raise ValueError("Unknown offline operation: " + str(operation))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("recording.importTelemetry", "recording.compare", "experiment.prepare", "recording.prepareReplay"))
    parser.add_argument("--spec", required=True, type=Path, help="Mapping, comparison or authoring JSON")
    parser.add_argument("--source", type=Path, help="CSV or MCAP file for recording.importTelemetry")
    parser.add_argument("--output", type=Path, help="Fresh output directory; omit for a read-only preparation/comparison")
    parser.add_argument("--base-dir", type=Path, help="Base for paths inside the spec; defaults to the spec's directory")
    args = parser.parse_args(argv)
    try:
        value = dispatch(args.operation, read_json(args.spec), output=args.output,
                         base_dir=args.base_dir or args.spec.resolve().parent, source=args.source)
        print(json.dumps(value, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, ImportError) as error:
        print(json.dumps({"error": str(error)}, allow_nan=False))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
