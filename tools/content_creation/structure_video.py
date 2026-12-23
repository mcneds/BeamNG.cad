"""Animate saved CGAL alpha-wrap and JBeam construction, frame tuning fields, or a CAD double-wishbone linkage sweep."""
import argparse
import json
from pathlib import Path
import sys

import cv2
import numpy as np

from frames import caption, write_clip


def projector(points):
    basis = np.array([[.50, .26], [.866, -.15], [0, -.95]])
    xy = np.asarray(points) @ basis
    center = (xy.max(0) + xy.min(0)) / 2
    scale = min(np.array([1050, 445]) / np.maximum(np.ptp(xy, axis=0), .001))

    def project(p):
        return np.int32((np.asarray(p) @ basis - center) * scale + [640, 408])

    return project


def lines(im, q, edges, color, width=1):
    if len(edges):
        cv2.polylines(im, list(q[np.asarray(edges, dtype=int)]), False, color, width, cv2.LINE_AA)


def backdrop(title):
    im = np.full((720, 1280, 3), (29, 34, 22), np.uint8)
    caption(im, title, (48, 77), 1.15)
    return im


GREEN = (172, 221, 100)
ORANGE = (106, 175, 255)


def wrap_animation(data):
    graph = data["graph"]
    grid = data["grid"]
    before, after = [np.array(data[k]["positions"]) for k in ("grid", "projected")]
    def connectivity(stage):
        return {tuple(sorted(edge)) for edge in stage["edges"]}
    if before.shape != after.shape or connectivity(grid) != connectivity(data["projected"]):
        raise ValueError("The projection tween needs matching source and target topology")
    project = projector(data["proxy"]["positions"])

    def draw(t, u):
        if u < .22:
            im = backdrop("CGAL alpha wrap")
            lines(im, project(data["proxy"]["positions"]), data["proxy"]["edges"], GREEN)
        elif u < .55:
            im = backdrop("Project the retained grid onto the CAD")
            alpha = np.clip((u-.28)/.24, 0, 1)
            lines(im, project(before + (after-before)*alpha), grid["edges"], GREEN, 2)
        else:
            im = backdrop("Weld the shell and add internal bracing")
            shell = data["hull"]
            lines(im, project(shell["positions"]), shell["edges"], GREEN, 2)
            edges = graph["edges"] + graph["addedEdges"]
            count = round(len(edges) * np.clip((u-.58)/.36, 0, 1))
            lines(im, project(graph["positions"]), edges[:count], ORANGE)
        return im
    return draw


def tune_animation(data, case_id):
    case = next(c for c in data["cases"] if c["id"] == case_id)
    first, last = case["samples"][0], case["samples"][-1]
    a, b = [np.array(v["displacements"]) for v in (first, last)]
    maximum = max(np.linalg.norm(d, axis=1).max() for d in (a, b))
    nodes = np.array(data["positions"])
    project = projector(nodes)
    edges = np.array(data["edges"])
    gain = .07 * np.max(np.ptp(nodes, axis=0)) / max(maximum, 1.e-12)
    def draw(t, u):
        alpha = np.clip((u-.27)/.43, 0, 1)
        displacements = (1-alpha)*a + alpha*b
        colors = np.linalg.norm(displacements, axis=1) / max(maximum, 1.e-12)
        intensity = np.minimum(15, (colors[edges].mean(1)*16).astype(int))
        q = project(nodes + gain*displacements)
        im = backdrop(f"Frame {case_id} under the same load")
        for i in range(16):
            col = tuple(map(int, np.array(GREEN)*(1-i/15) + np.array(ORANGE)*i/15))
            lines(im, q, edges[intensity==i], col)
        caption(im, f"Initial {first['compliance']/case['target']:.2f}x CAD   /   "
                    f"Fitted {last['compliance']/case['target']:.2f}x CAD", (50, 640))
        caption(im, "Saved endpoint displacement fields; magnified and blended for display.", (50, 685), .6)
        return im
    return draw


def linkage_animation(data, corner, travel):
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "dependencies/cad-calibration/Test Harness"))
    from frame_harness.vehicle_motion import Predictor

    mechanism = Predictor(data).mechanisms[corner]
    names = ["upper_inner_front", "upper_inner_rear", "upper_ball", "lower_inner_front",
             "lower_inner_rear", "lower_ball", "shock_top", "shock_bottom", "hub"]
    edges = [[0, 2], [1, 2], [3, 5], [4, 5], [2, 5], [5, 8]]
    previous = None
    poses = []
    for height in np.linspace(-travel, travel, 81):
        previous, pose = mechanism.solve(height, 0, previous)
        poses.append(np.array([pose[k] for k in names]))
    rest = poses[40]
    center = rest.mean(0)
    schematic = (rest-center)*[.68, .75, .75] + center
    project = projector(np.vstack(poses))
    def draw(t, u):
        im = backdrop(f"Fit the {corner} double wishbone to CAD hardpoints")
        alpha = np.clip(u/.42, 0, 1)
        index = round(40 + 40*np.sin(max(0, u-.42)*2*np.pi/.58))
        q = project((1-alpha)*schematic + alpha*poses[index])
        lines(im, q, edges, GREEN, 4)
        lines(im, q, [[6, 7]], ORANGE, 5)
        for xy in q:
            cv2.circle(im, tuple(xy), 6, (228, 238, 230), 2, cv2.LINE_AA)
        caption(im, "Schematic dimensions to CAD hardpoints" if u<.42 else
                "Wheel travel from the CAD constraint solver", (48, 675))
        return im
    return draw


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["wrap", "tune", "linkage"])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=float, default=8)
    parser.add_argument("--case", default="torsion")
    parser.add_argument("--corner", default="FL", choices=["FL", "FR"])
    parser.add_argument("--travel", type=float, default=.055, help="Positive half travel in metres")
    args = parser.parse_args()
    state = json.loads(args.source.read_bytes())
    if args.mode == "wrap":
        renderer = wrap_animation(state)
    elif args.mode == "tune":
        renderer = tune_animation(state, args.case)
    else:
        renderer = linkage_animation(state, args.corner, args.travel)
    write_clip(args.output, args.seconds, renderer)

