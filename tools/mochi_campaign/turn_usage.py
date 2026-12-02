"""Compare cached and uncached tokens, context growth and elapsed time between two completed agent turns in local Codex rollouts."""
import argparse
import json
from pathlib import Path


def measure(path, turn):
    previous = None
    active = False
    requests = []
    model = None
    compactions = 0
    with path.open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            data = row.get("payload", {})
            event = data.get("type")
            if event == "task_started":
                active = data["turn_id"] == turn
            if active and row["type"] == "turn_context":
                model = data.get("model")
            if active and row["type"] == "compacted":
                compactions += 1
            if event == "token_count" and data.get("info"):
                info = data["info"]
                total = info["total_token_usage"]
                if active and total != previous:
                    requests.append(info["last_token_usage"])
                previous = total
            if event == "task_complete" and data["turn_id"] == turn:
                if not requests:
                    raise ValueError(f"No recorded request usage for {turn}")
                sizes = [item["input_tokens"] for item in requests]
                growth = max(sizes) - sizes[0]
                growth_rate = growth / max(1, sizes.index(max(sizes)))
                return {"model": model, "requests": len(sizes), "peak_input": max(sizes),
                        "growth_to_peak": growth, "compactions": compactions,
                        "input_growth_per_request_to_peak": round(growth_rate, 1),
                        "uncached_input_tokens": sum(r["input_tokens"] - r["cached_input_tokens"] for r in requests),
                        "duration_ms": data.get("duration_ms"),
                        **{k: sum(req[k] for req in requests) for k in
                           ("input_tokens", "cached_input_tokens", "output_tokens")}}
    raise ValueError(f"No completed turn {turn} in {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("before", "after"):
        parser.add_argument(label + "_rollout", type=Path)
        parser.add_argument(label + "_turn")
    args = parser.parse_args()
    try:
        before = measure(args.before_rollout, args.before_turn)
        after = measure(args.after_rollout, args.after_turn)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps({"before": before, "after": after,
                      "delta": {k: after[k] - before[k] for k in before
                                if isinstance(before[k], (int, float)) and isinstance(after[k], (int, float))}}))


if __name__ == "__main__":
    main()
