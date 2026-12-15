"""Stage the managed Windows Python distribution and the registered worker sources."""
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def stage(target):
    if sys.version_info[:3] != (3, 12, 16) or sys.prefix != sys.base_prefix:
        raise RuntimeError("Use the managed Windows CPython 3.12.16 installation directly.")
    python = Path(sys.base_prefix)
    runtime = target / "runtime"
    runtime.mkdir()
    for name in ("python.exe", "python3.dll", "python312.dll", "vcruntime140.dll",
                 "vcruntime140_1.dll", "LICENSE.txt"):
        copy(python / name, runtime / name)
    for directory in ("DLLs", "Lib"):
        shutil.copytree(python / directory, runtime / directory,
                        ignore=shutil.ignore_patterns("site-packages", "__pycache__", "ensurepip", "*.pyc"))

    app = ROOT / "beamng.cad"
    for item in ET.parse(app / "RuntimeFiles.props").iter("CadRuntimeFile"):
        relative = Path(item.attrib["Include"])
        if relative.parts[0] == "FramePipeline":
            copy(app / relative, target / relative)
    for folder in ("Test Harness/frame_harness", "Vehicle Wizard/vehicle_wizard"):
        source = ROOT / "dependencies/cad-calibration" / folder
        for file in source.rglob("*"):
            if file.suffix in {".py", ".lua"}:
                copy(file, target / "FramePipeline/calibration" / folder / file.relative_to(source))
    for name in ("desktop.py", "workspace.py"):
        copy(app / "Standalone" / name, target / "Standalone" / name)
    for name in ("LICENSE", "LICENSE-EXCEPTION.txt", "THIRD-PARTY-NOTICES.md"):
        copy(ROOT / name, target / name)


if __name__ == "__main__":
    stage(Path(sys.argv[1]))
