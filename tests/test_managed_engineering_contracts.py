"""Run the production C# owners with managed fixture adapters, without native apps."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/architecture"
DOTNET = os.environ.get("DOTNET_HOST_PATH") or shutil.which("dotnet")


@unittest.skipUnless(DOTNET, ".NET 8 or later SDK is required for source-linked managed contract fixtures")
class ManagedEngineeringContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        versions = subprocess.check_output([DOTNET, "--list-sdks"], text=True, timeout=30)
        majors = {int(match.group(1)) for match in re.finditer(r"^(\d+)\.", versions, re.MULTILINE)}
        supported = sorted(major for major in majors if major >= 8)
        if not supported:
            raise unittest.SkipTest(".NET 8 or later SDK is required")
        cls.framework = "net" + str(supported[0]) + ".0"

    def run_fixture(self, name):
        project = FIXTURES / name / (name + ".csproj")
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            output = run / "out"
            env = dict(os.environ, DOTNET_CLI_HOME=str(run / "cli"),
                       DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1",
                       DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1")
            build = subprocess.run(
                [DOTNET, "build", str(project), "--configuration", "Release", "--nologo",
                 "--configfile", str(FIXTURES / "NuGet.Config"),
                 "-p:TargetFramework=" + self.framework,
                 "-p:BaseIntermediateOutputPath=" + str(run / "obj") + os.sep,
                 "-p:OutputPath=" + str(output) + os.sep],
                env=env, text=True, capture_output=True, timeout=120)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            result = subprocess.run([DOTNET, str(output / (name + ".dll"))],
                                    env=env, text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("contracts passed", result.stdout)
            sys.stderr.write(result.stdout)

    def test_coilover_and_mount_owners(self):
        self.run_fixture("ManagedContracts")

    def test_template_owner(self):
        self.run_fixture("TemplateContracts")
