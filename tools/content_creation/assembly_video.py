"""Render an exploded assembly or highlighted CAD body role from tagged SolidWorks STL exports."""
import argparse
import json
from pathlib import Path

import numpy as np
import vtk
from vtk.util.numpy_support import vtk_to_numpy

from frames import write_clip


def geometry(component, source_dir):
    base = source_dir / component["GeometryDirectory"]
    merged = vtk.vtkAppendPolyData()
    for body in component["BodyIds"]:
        path = base / (body + ".stl")
        if not path.is_file():
            raise FileNotFoundError(path)
        reader = vtk.vtkSTLReader()
        reader.SetFileName(str(path))
        reader.Update()
        merged.AddInputData(reader.GetOutput())
    merged.Update()
    if merged.GetOutput().GetNumberOfPoints() == 0:
        raise ValueError(f"No exported triangles in {component['Name']}")
    return merged.GetOutput()


def render(args):
    groups = json.loads(args.snapshot.read_bytes())["Components"]
    roles = {g["MvpRole"] for g in groups}
    if args.highlight and args.highlight not in roles:
        raise ValueError(f"Unknown role. Available roles: {', '.join(sorted(roles))}")
    scene = vtk.vtkRenderer()
    scene.SetBackground(.055, .094, .106)
    scene.SetBackground2(.10, .17, .18)
    scene.GradientBackgroundOn()
    window = vtk.vtkRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetMultiSamples(0)
    window.SetSize(1280, 720)
    window.AddRenderer(scene)
    actors, centers = [], []
    for group in groups:
        mesh = geometry(group, args.snapshot.parent)
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(mesh)
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        actor.RotateX(90)  # SolidWorks assembly metres to vehicle coordinates.
        role = group["MvpRole"]
        col = (.96, .67, .39) if args.highlight == role else (.57, .70, .72)
        if args.highlight and role != args.highlight:
            col = (.27, .33, .36)
        actor.GetProperty().SetColor(*col)
        actor.GetProperty().SetAmbient(.29)
        scene.AddActor(actor)
        actors.append((role, actor))
        centers.append(actor.GetCenter())
    origin = np.array(scene.ComputeVisiblePropBounds()).reshape(3, 2).mean(axis=1)
    offsets = (np.array(centers) - origin) * args.spread
    def move(fraction):
        for (role, actor), offset in zip(actors, offsets):
            if role != "frame":
                actor.SetPosition(*(fraction * offset))
    move(1)
    camera = scene.GetActiveCamera()
    camera.SetPosition(*(origin + [3, -2.1, 1.15]))
    camera.SetFocalPoint(*origin)
    camera.SetViewUp(0, 0, 1)
    camera.ParallelProjectionOn()
    scene.ResetCamera()
    capture = vtk.vtkWindowToImageFilter()
    capture.SetInput(window)
    capture.ReadFrontBufferOff()
    def draw(t, u):
        move(1-u*u*(3-2*u))
        scene.ResetCameraClippingRange()
        window.Render()
        capture.Modified()
        capture.Update()
        rgb = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars())
        return np.ascontiguousarray(rgb.reshape(720, 1280, 3)[::-1, :, ::-1])
    try:
        write_clip(args.output, args.seconds, draw)
    finally:
        window.Finalize()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--highlight", help="MvpRole to highlight")
    p.add_argument("--spread", type=float, default=.7, help="Set to zero for an assembled view")
    p.add_argument("--seconds", type=float, default=5)
    render(p.parse_args())

