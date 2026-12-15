"""Exercise production appearance code with real interop signatures and managed fakes.

These are offline call-contract checks; they do not qualify SolidWorks rendering.
The compiled-add-in checks also execute the companion's actual capture and receipt code.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests/fixtures/appearance/NativeAppearanceProbe/NativeAppearanceProbe.csproj"
DOTNET = os.environ.get("DOTNET_HOST_PATH") or shutil.which("dotnet")
REQUIRED = os.environ.get("REQUIRE_NATIVE_APPEARANCE_PROBE") == "1"
ASSEMBLY = Path(os.environ.get("BEAMNG_APPEARANCE_ASSEMBLY", ROOT / "beamng.cad/bin/ci/beamng.cad.dll"))


class NativeAppearanceContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not DOTNET:
            if REQUIRED:
                raise AssertionError(".NET 8 or later SDK is required for native appearance contracts")
            raise unittest.SkipTest(".NET 8 or later SDK is required for native appearance contracts")
        versions = subprocess.check_output([DOTNET, "--list-sdks"], text=True, timeout=30)
        supported = sorted({int(m.group(1)) for m in re.finditer(r"^(\d+)\.", versions, re.MULTILINE)
                            if int(m.group(1)) >= 8})
        if not supported:
            if REQUIRED:
                raise AssertionError(".NET 8 or later SDK is required for native appearance contracts")
            raise unittest.SkipTest(".NET 8 or later SDK is required for native appearance contracts")
        cls.temporary = tempfile.TemporaryDirectory(prefix="native-appearance-contracts-")
        cls.addClassCleanup(cls.temporary.cleanup)
        root = Path(cls.temporary.name)
        cls.output = root / "out"
        cls.env = dict(os.environ, DOTNET_CLI_HOME=str(root / "cli"),
                       DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1",
                       DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1")
        command = [DOTNET, "build", str(PROBE), "--configuration", "Release", "--nologo",
                   "-p:ProbeTargetFramework=net" + str(supported[0]) + ".0",
                   "-p:BaseIntermediateOutputPath=" + str(root / "obj") + os.sep,
                   "-p:OutputPath=" + str(cls.output) + os.sep]
        if ASSEMBLY.is_file():
            command.append("-p:SolidWorksInteropDirectory=" + str(ASSEMBLY.parent.resolve()))
        result = subprocess.run(command, env=cls.env, capture_output=True, text=True, timeout=180)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def run_probe(self, *arguments):
        result = subprocess.run([DOTNET, str(self.output / "NativeAppearanceProbe.dll"), *arguments],
                                env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("contracts passed", result.stdout)
        sys.stderr.write(result.stdout)

    def test_native_copy_order_refusals_diagnostics_and_cancellation(self):
        self.run_probe()

    def test_compiled_companion_bypass_and_receipt_compatibility(self):
        if not ASSEMBLY.is_file():
            if REQUIRED:
                self.fail("Built add-in is required; set BEAMNG_APPEARANCE_ASSEMBLY to beamng.cad.dll")
            self.skipTest("Built add-in required for companion capture and receipt contracts")
        self.run_probe("--assembly", str(ASSEMBLY.resolve()))


if __name__ == "__main__":
    unittest.main()
