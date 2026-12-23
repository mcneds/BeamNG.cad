"""Run the scheduled publisher without a Windows console or a persistent shell."""
from contextlib import redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import subprocess

import publish


def main():
    # Bootstrap the existing development storage and user-bound DPAPI credential.
    # The result travels through a private pipe, never the command line or log.
    bootstrap = """
        $ErrorActionPreference = 'Stop'
        . .\\Start-Publisher.ps1 -InitializeOnly | Out-Null
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
        @{run=$env:BEAMNG_CAD_RUN_ROOT; token=$env:MOCHI_PUBLISH_TOKEN} | ConvertTo-Json -Compress
    """
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", bootstrap],
        cwd=Path(__file__).resolve().parent, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW, check=True, timeout=60,
    )
    settings = json.loads(result.stdout)
    os.environ["MOCHI_PUBLISH_TOKEN"] = settings["token"]
    with (Path(settings["run"]) / "publisher.log").open("a", encoding="utf-8", buffering=1) as log:
        with redirect_stdout(log), redirect_stderr(log):
            publish.main()


if __name__ == "__main__":
    main()
