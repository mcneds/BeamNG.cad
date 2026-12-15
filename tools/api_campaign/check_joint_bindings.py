"""Check the private editor/client fixture against the shipped binding and endpoint resolvers."""
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "beamng.cad" / "FramePipeline"))
import driveline
import joint_authoring


def prepare(directory):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
    from test_driveline import graph
    spec = graph("rwd")
    spec["version"] = 2
    for device in spec["devices"]:
        if device["component"] == "motor":
            device["component"] = "left"
        for port in device["ports"]:
            if port["endpoint"] == "motor_output1":
                port["endpoint"] = "port"
        device["parameters"] = [{"Key": k, "Value": v} for k, v in device["parameters"].items()]
    for endpoint in spec["endpoints"]:
        if endpoint["component"] == "motor":
            endpoint["component"] = "left"
        if endpoint["id"] == "motor_output1":
            endpoint.update(id="port", member="slider", axis_anchor="axis-point")
        endpoint["position"] = [.002, .003, .004]
    spec["connections"][0]["a"] = "port"
    (directory / "endpoint-input.json").write_text(json.dumps(spec), encoding="utf-8")


def verify(directory):
    for action in ("center", "anchor", "mirror", "add", "remove", "leftToRight", "rightToLeft", "endpoint"):
        raw = (directory / (action + ".project.json")).read_bytes()
        receipt = json.loads((directory / (action + ".receipt.json")).read_bytes())
        if hashlib.sha256(raw).hexdigest() != receipt["SavedProjectSha256"]:
            raise ValueError(action + " saved revision differs from the receipt")
        project = json.loads(raw)
        points = joint_authoring.resolve_bindings(project)
        change, = receipt["Changes"]
        if action == "endpoint":
            endpoint, = (e for e in driveline.resolve(project)["endpoints"] if e["id"] == "port")
            if (endpoint["position"] != change["ResolvedPointMetres"] or
                    endpoint["axis"] != change["EffectiveEndpointAxis"] or endpoint["axis"] != [1, 0, 0]):
                raise ValueError("Resolved driveline centre or effective axis differs")
        elif action == "remove":
            if change["Previous"]["TargetId"] in points or "FR.shock_top" not in points:
                raise ValueError("Mirror removal did not preserve the original point")
        else:
            target = change["Current"]["TargetId"]
            point = points[target]
            if action in ("center", "anchor", "mirror") and point != change["ResolvedPointMetres"]:
                raise ValueError(action + " saved point differs from the worker")
            if action in ("add", "leftToRight", "rightToLeft", "mirror"):
                x, y, z = points[change["Current"]["MirrorRequest"]]
                if point != [-x, y, z]:
                    raise ValueError(action + " body reflection differs from the worker")
        print("PASS worker", action)


if __name__ == "__main__":
    {"prepare": prepare, "verify": verify}[sys.argv[1]](Path(sys.argv[2]))
