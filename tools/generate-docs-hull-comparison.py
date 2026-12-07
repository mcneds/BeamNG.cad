"""Pack the compiled preview meshes into a portable handbook scene in metres."""
import argparse
import hashlib
import json
import math
import shutil
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pack(native_directory, prepared, destination):
    native = json.loads((native_directory / "native-scenes.json").read_bytes())
    # Native geometry is scaled to a unit bounding diagonal for rendering.
    center, scale = native["centerMetres"], native["scaleMetres"]

    def metres(point):
        return tuple(v * scale + origin for v, origin in zip(point, center))

    cad = native["source"]
    vertices = {}
    indices = [
        vertices.setdefault(tuple(round(v, 7) for v in metres(cad["points"][index])), len(vertices))
        for index in cad["triangles"]
    ]

    def segments(kind):
        points = native[kind]["points"]
        if len(points) % 12:
            raise ValueError(f"{kind} is not a native line-strip overlay")
        lines = []
        for i in range(0, len(points), 12):
            # The native renderer gives each segment two crossed quads.
            # Average opposite corners of the first quad to recover the endpoints.
            for a, b in ((0, 5), (1, 2)):
                lines.append([round(v, 9) for v in metres(
                    [(x + y) / 2 for x, y in zip(points[i + a], points[i + b])]
                )])
        return lines

    estimate, exact = segments("proxy"), segments("prepared")
    off = prepared / "mochi_hull.off"
    native_vertices = set(map(tuple, exact))
    rows = off.read_text().splitlines()
    vertex_count = int(rows[1].split()[0])
    off_vertices = [tuple(map(float, row.split())) for row in rows[2:2 + vertex_count]]
    # Both directions exclude silently dropped vertices.
    if len(native_vertices) != vertex_count or any(
        max(min(math.dist(vertex, other) for other in target) for vertex in source) > 1e-8
        for source, target in ((native_vertices, off_vertices), (off_vertices, native_vertices))
    ):
        raise ValueError("The prepared preview does not match the saved OFF vertices")
    result = {
        "units": "metres",
        "center": center,
        "scale": scale,
        "camera": native["camera"],
        "horizontalFov": native["horizontalFov"],
        "positions": list(vertices),
        "triangles": [indices[i:i + 3] for i in range(0, len(indices), 3)],
        "estimate": estimate,
        "prepared": exact,
        "sourceHashes": {filename: digest(prepared / filename)
                         for filename in ("frame.stl", "geometry.json", "mochi_hull.off")},
    }
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "scene.json").write_bytes((json.dumps(result, separators=(",", ":")) + "\n").encode())
    for name in ("proxy.png", "prepared.png"):
        shutil.copyfile(native_directory / name, destination / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native_directory", type=Path)
    parser.add_argument("prepared", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    pack(args.native_directory, args.prepared, args.destination)
