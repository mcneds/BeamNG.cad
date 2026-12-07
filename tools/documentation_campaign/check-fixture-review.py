"""Check the handbook flex scene against its saved generation and compiled editor capture."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def load(path):
    return json.loads(path.read_bytes())


def check(generation, native):
    root = Path(__file__).resolve().parents[2]
    graph = load(root / "website/src/handbook/flex-fixture.json")
    saved = load(generation / "review.json")
    capture = load(native / "native-state.json")
    native_data = load(native / "fixture.json")
    assert native_data == graph
    assert hashlib.sha256((generation / "review.json").read_bytes()).hexdigest() == capture["reviewSha256"]
    assert hashlib.sha256((generation / "source/mochi_raw.jbeam").read_bytes()).hexdigest() == graph["graphSha256"] == saved["graph_sha256"]
    assert graph["nodes"] == saved["nodes"] and graph["beams"] == saved["beams"]
    assert graph["case"] == "Flex loads"
    assert graph["fixed"] == saved["fixtures"]["flex"]["fixed_nodes"]
    assert graph["loads"] == saved["fixtures"]["flex"]["load_vectors"]
    assert set(graph["loads"]) == set(saved["fixtures"]["flex"]["load_nodes"])
    assert set(graph["fixed"]).isdisjoint(graph["loads"])
    assert math.isclose(sum(math.sqrt(sum(x*x for x in v)) for v in graph["loads"].values()), 1)
    assert (native / "graph.png").read_bytes() == (root / "website/public/assets/fixtures/flex.png").read_bytes()
    nodes = {n["id"]: n["position"] for n in graph["nodes"]}
    limits = [(min(axis), max(axis)) for axis in zip(*nodes.values())]
    center = [(hi + lo)/2 for lo, hi in limits]
    width, height = capture["size"]
    scale = min(width, height)*.65/max(hi-lo for lo, hi in limits)
    cy, sy = math.cos(graph["yaw"]), math.sin(graph["yaw"])
    cp, sp = math.cos(graph["pitch"]), math.sin(graph["pitch"])
    assert set(capture["projected"]) == set(graph["fixed"]) | set(graph["loads"])
    for key, screen in capture["projected"].items():
        x, y, z = [v-c for v, c in zip(nodes[key], center)]
        expected = [width/2 + scale*(x*cy-y*sy), height/2 - scale*(z*cp-(x*sy+y*cy)*sp)]
        assert math.dist(screen, expected) < .001, key
    print(f'{len(graph["nodes"])} nodes, {len(graph["beams"])} beams, all support and load positions within 0.001 native pixels')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generation", type=Path)
    parser.add_argument("native", type=Path)
    args = parser.parse_args()
    check(args.generation, args.native)
