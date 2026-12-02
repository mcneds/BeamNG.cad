"""Score front tire mixed-slip bench force windows against a frozen operating-point plan and sealed tire reference."""
import argparse
import json
import math
from pathlib import Path
from statistics import mean


def load(path):
    return json.loads(path.read_bytes())


def force_model(load_n, slip, angle, parameters):
    mu, kx, ky = parameters[:3]
    sx, sy = slip * kx / mu, -math.radians(angle) * ky / mu
    magnitude = math.hypot(sx, sy)
    if magnitude < 1e-9:
        return 0, 0
    force = load_n * mu * math.sin(min(math.pi / 2, 1.45 * math.atan(magnitude / 1.45))) / magnitude
    return force * sx, force * sy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("frozen_plan", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plan = load(args.native / "plan.json")
    reference = load(args.reference)
    front = reference["tire_inputs"]["firm_front_10pct_lower"][0]
    if plan != load(args.frozen_plan):
        raise ValueError("Native run does not match the frozen test plan")
    gates = plan["gates"]
    runs = {}
    for model, setup in plan["cases"].items():
        folder = args.native / model
        data, end = (load(folder / name) for name in ("tire.json", "completion.json"))
        if end["status"] != "completed" or any(end["damage"].values()):
            raise ValueError(f"Damaged or incomplete fixture {model}")
        if not all(abs(data[k] - 1 / plan["physics_hz"]) < 1e-8 for k in ("minimum_dt", "maximum_dt")):
            raise ValueError(f"Unexpected solver clock in {model}")
        if [row["condition"] for row in data["windows"]] != setup["conditions"]:
            raise ValueError(f"Unexpected native conditions in {model}")
        rows = {}
        for row in data["windows"]:
            condition = row["condition"]
            kind = condition["kind"]
            target_slip = setup["kappa"] if kind == "torque_control" else condition["kappa"]
            checks = {
                "load": abs(row["fz"] - condition["load"]) / condition["load"] <= gates["load_fraction"],
                "speed": abs(row["speed"] - setup.get("road_speed", setup["speed"])) <= gates["speed_m_s"],
                "alpha": abs(row["alpha"] - condition["alpha"]) <= gates["alpha_deg"],
                "camber": abs(row["camber_deg"] - setup["inclination_deg"]) <= gates["camber_deg"],
                "slip": abs(row["kappa"] - target_slip) <= gates["slip"],
                "spin": row["spin_slip_std"] <= gates["spin_slip_std"],
                "heading": abs(row["heading_error_deg"]) <= gates["heading_deg"],
            }
            model_fx, model_fy = force_model(row["fz"], row["kappa"], row["alpha"], front)
            rows[condition["name"]] = {**row, "gates": checks, "eligible": all(checks.values()),
                                       "model_fx_n": model_fx, "model_fy_n": model_fy,
                                       "normalized_residual": {
                                           "fx": (row["fx"] - model_fx) / row["fz"],
                                           "fy": (row["fy"] - model_fy) / row["fz"]}}
        mixed_pair = [row for row in rows.values() if row["condition"]["kind"] == "mixed"]
        straight = [row for row in rows.values() if row["condition"]["kind"] == "free"]
        lateral = [row for row in rows.values() if row["condition"]["kind"] == "lateral"]
        runs[model] = {
            "setup": setup, "damage": end["damage"], "windows": rows,
            "eligible_mixed": sum(row["eligible"] for row in mixed_pair),
            "two_qualified_mixed": len(mixed_pair) >= 2 and all(row["eligible"] for row in mixed_pair),
            "straight_lateral_force_n": [row["fy"] for row in straight],
            "lateral_force_repeat_range_n": max(r["fy"] for r in lateral) - min(r["fy"] for r in lateral),
            "mean_free_roll_road_angle_lateral_force_n": mean(r["fy"] for r in lateral),
        }
    args.output.write_text(json.dumps({"scope": plan["scope"], "source": str(args.native), "runs": runs},
                              indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print({key: [r["eligible_mixed"], [label for label, window in r["windows"].items() if window["eligible"]]]
           for key, r in runs.items()})


if __name__ == "__main__":
    main()
