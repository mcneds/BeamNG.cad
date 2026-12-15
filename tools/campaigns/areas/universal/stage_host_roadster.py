"""Stage only the pinned synthetic capture for the Windows add-in regression."""
import json
import shutil
from pathlib import Path
import sys

from check_seat_camera import ARCHIVE_SHA, FIXTURE, digest, unpack_capture
from component_representation import acknowledgement
from vehicle_capture import _stage_inputs


def stage(work):
    archive = FIXTURE / "capture.zip"
    if digest(archive) != ARCHIVE_SHA:
        raise ValueError("Review the changed benchmark before testing the add-in")
    manifest = unpack_capture(archive, work / "sealed")
    _, _, _, project, external = _stage_inputs(manifest, digest(manifest), work)
    # Recreate the sealed receipt's two relative paths under the isolated working directory.
    prefix = "source-tree/ownership-calibration/generation/source/"
    if set(external) != {prefix + "cad_source.dae", prefix + "material-snapshot.json"} or project.get("VehicleCalibration"):
        raise ValueError("Review additional fixture dependencies")
    (work / prefix).mkdir(parents=True)
    for name, file in external.items():
        shutil.copyfile(file, work / name)
    # This synthetic template omitted the zero-valued, unused custom mass field.
    # Represent it exactly as the add-in serializer does before testing either host.
    visual, = [c for c in project["Components"] if c["Representation"] == "visual_only"]
    if (visual["Id"] != "panel_nose" or visual["MassPolicy"] != "cad"
            or "CustomMassKg" in visual or acknowledgement(visual) != visual["MassAcknowledgement"]):
        raise ValueError("Review changed panel settings or geometry")
    visual["CustomMassKg"] = 0
    visual["MassAcknowledgement"] = acknowledgement(visual)
    with (work / "roadster.json").open("x", encoding="utf-8") as stream:
        json.dump(project, stream, allow_nan=False)


if __name__ == "__main__":
    stage(Path(sys.argv[1]).resolve())
