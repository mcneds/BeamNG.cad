"""Storage policy for native development runs."""

import os
from pathlib import Path
import shutil


def development_root():
    configured = os.environ.get("BEAMNG_CAD_DEV_ROOT")
    if not configured and os.name == "nt":
        # Rider and long-lived agent processes can predate the user setting.
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                configured, _ = winreg.QueryValueEx(key, "BEAMNG_CAD_DEV_ROOT")
        except FileNotFoundError:
            pass
    if not configured:
        return None

    root = Path(configured)
    if not root.is_absolute():
        raise ValueError("BEAMNG_CAD_DEV_ROOT must be an absolute path")
    root = root.resolve()
    if os.name == "nt" and root.drive.casefold() == os.environ.get("SystemDrive", "C:").casefold():
        raise ValueError("BEAMNG_CAD_DEV_ROOT must be outside the Windows system drive")
    return root


def check_development_paths(*paths):
    """Check the configured volume before staging profiles or evidence."""
    configured = development_root()
    if configured is None:
        return
    if not configured.is_dir():
        raise RuntimeError(f"Development storage is unavailable at {configured}")

    system_drive = os.environ.get("SystemDrive", "C:").casefold()
    checked = set()
    for path in paths:
        target = Path(path).resolve()
        if os.name == "nt" and target.drive.casefold() == system_drive:
            raise ValueError(f"Development output is on the Windows system drive at {target}. "
                             f"Use a run directory under {configured}.")
        if target.drive.casefold() != configured.drive.casefold():
            raise ValueError(f"Development output at {target} is outside the configured drive. "
                             f"Use a run directory under {configured}.")
        if target.anchor in checked:
            continue
        ancestor = next((p for p in (target, *target.parents) if p.is_dir()), target)
        free = shutil.disk_usage(ancestor).free
        if free < 8 * 1024**3:
            raise RuntimeError(f"Insufficient development space at {target}: "
                               f"{free / 1024**3:.2f} GiB free; require 8 GiB before a native run")
        checked.add(target.anchor)
