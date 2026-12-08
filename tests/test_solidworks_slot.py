import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LaunchRouting(unittest.TestCase):
    def test_native_development_launches_and_registration_use_the_slot(self):
        for path in (ROOT / "tools").rglob("*"):
            if path.suffix not in (".ps1", ".py", ".cs") or path.name == "SolidWorksSlot.ps1":
                continue
            source = path.read_text(encoding="utf-8-sig")
            with self.subTest(path=path.name):
                self.assertNotRegex(source, r"(?i)\bsldworks\.exe\b",
                                    "Start the native process with Start-OwnedSolidWorks.")
                if path.name == "Test-LimitStrapOwnership.ps1":
                    # The offline fixture extracts only the process-owned scope and
                    # supplies this inert launcher; it must not reserve real CAD.
                    self.assertIn("function Start-OwnedSolidWorks { $ownedProcess }", source)
                    continue
                if path.name in ("Decline-MirrorFeatureRecognition.ps1", "Watch-RearDialogs.ps1"):
                    # These former companion processes cannot wait on the lease held
                    # by their blocked native caller. They must fail before any action.
                    self.assertRegex(source, r"\Aparam\([^\n]*\)\s*throw 'Standalone watcher retired:[^'\n]*'\s*\Z")
                    continue
                if path.suffix == ".ps1" and (re.search(r'(?i)GetActiveObject\("SldWorks|GetRunningObjectTable|\$SolidWorksProcessId\b|Connect-SolidWorks|GetTypeFromProgID\("SldWorks\.Application"\)|\bStart-OwnedSolidWorks\b|\bRegAsm\.exe\b', source)):
                    self.assertIn("Enter-SolidWorksSlot ", source)
                    self.assertIn("finally { Exit-SolidWorksSlot ", source)


@unittest.skipUnless(os.name == "nt", "Windows native slot")
class SolidWorksSlotTests(unittest.TestCase):
    def test_guarded_powershell_scripts_parse_without_execution(self):
        paths = [str(path) for path in (ROOT / "tools").rglob("*.ps1")
                 if "Enter-SolidWorksSlot " in path.read_text(encoding="utf-8-sig")]
        paths.extend(str(ROOT / "tools" / name) for name in (
            "Assert-SolidWorksBuildLease.ps1", "Test-LimitStrapOwnership.ps1",
            "Decline-MirrorFeatureRecognition.ps1", "Watch-RearDialogs.ps1"))
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "scripts.json"
            manifest.write_text(json.dumps(paths), encoding="utf-8")
            command = """
            $ErrorActionPreference='Stop'
            foreach ($path in (Get-Content -LiteralPath $env:SLOT_TEST_SCRIPTS -Raw | ConvertFrom-Json)) {
                $tokens=$null; $errors=$null
                $null=[Management.Automation.Language.Parser]::ParseFile($path,[ref]$tokens,[ref]$errors)
                if ($errors.Count) { throw ($path+': '+($errors | Out-String)) }
            }
            """
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                    env=dict(os.environ, SLOT_TEST_SCRIPTS=str(manifest)), capture_output=True,
                                    text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_owner_contained_dialog_observer_and_competing_process(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, SLOT_DIALOG_SOURCE=str(ROOT / "tools/SolidWorksDialogObserver.cs"),
                       SLOT_DIALOG_CHECK=str(ROOT / "tests/SolidWorksDialogObserverCheck.cs"),
                       SLOT_DIALOG_ROOT=temp)
            command = """
            $ErrorActionPreference='Stop'
            Add-Type -ReferencedAssemblies System,System.Core,System.Windows.Forms,System.Drawing -TypeDefinition (
                (Get-Content -LiteralPath $env:SLOT_DIALOG_SOURCE -Raw) + [Environment]::NewLine +
                (Get-Content -LiteralPath $env:SLOT_DIALOG_CHECK -Raw))
            [BeamNG.Cad.Development.SolidWorksDialogObserverCheck]::Run($env:SLOT_DIALOG_ROOT)
            """
            owner = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-Command", command],
                                     cwd=temp, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True)
            output = queue.Queue()
            def read_lines():
                for line in owner.stdout:
                    output.put(line.strip())
                output.put(None)
            reader = threading.Thread(target=read_lines, daemon=True)
            reader.start()
            contender = """
            $ErrorActionPreference='Stop'
            try {
                $lock=[IO.File]::Open((Join-Path $env:SLOT_DIALOG_ROOT 'lease.lock'),'OpenOrCreate','ReadWrite','None')
                $lock.Dispose(); 'acquired'
            } catch [IO.IOException] { 'busy' }
            """
            try:
                dispatches = []
                for phase in ("observer-ready", "observer-stopped", "dialog-handler-blocked", "dialog-handler-completed"):
                    observed = output.get(timeout=20)
                    while observed == "Completed owned SolidWorks dialog dispatch: FeatureWorks -> No":
                        dispatches.append(observed)
                        observed = output.get(timeout=20)
                    if observed is None:
                        owner.wait(timeout=5)
                        self.fail(owner.stderr.read() or "Observer fixture exited before " + phase)
                    self.assertEqual(observed, phase)
                    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", contender],
                                            env=env, capture_output=True, text=True, timeout=15)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), "busy")
                    owner.stdin.write("continue\n")
                    owner.stdin.flush()
                owner.wait(timeout=20)
                error = owner.stderr.read()
                self.assertEqual(owner.returncode, 0, error)
                remaining = []
                while True:
                    line = output.get(timeout=5)
                    if line is None:
                        break
                    remaining.append(line)
                self.assertIn("PASS owned observer ordering, identity, matching and isolated modal flow", remaining)
                self.assertEqual(len(dispatches), 1, "The delayed button dispatch completed before disposal returned.")
            finally:
                if owner.poll() is None:
                    owner.kill()
                    owner.wait(timeout=10)
                reader.join(timeout=5)
                for stream in (owner.stdin, owner.stdout, owner.stderr):
                    stream.close()
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", contender],
                                    env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "acquired")

    def test_retired_watchers_and_unowned_observer_refuse_before_acting(self):
        with tempfile.TemporaryDirectory() as temp:
            for name in ("Decline-MirrorFeatureRecognition.ps1", "Watch-RearDialogs.ps1"):
                result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                                         str(ROOT / "tools" / name), "-SolidWorksProcessId", "1"],
                                        cwd=temp, capture_output=True, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Standalone watcher retired", result.stderr)
                self.assertEqual(list(Path(temp).iterdir()), [])
            command = """
            $ErrorActionPreference='Stop'
            . $env:SLOT_DIALOG_HELPER
            foreach ($value in @($null,[pscustomobject]@{
                Lock=[pscustomobject]@{CanWrite=$true};
                Record=[pscustomobject]@{ownerPid=($PID+1);nativePid=$PID;nativeStarted='not parsed'}
            })) {
                $BeamNGSolidWorksLease=$value
                try { Start-SolidWorksDialogObserver; throw 'unexpected observer' }
                catch { if ($_.Exception.Message -notmatch 'solidworks_observer_requires_owner') { throw } }
            }
            'refused'
            """
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                    cwd=temp, env=dict(os.environ, SLOT_DIALOG_HELPER=str(ROOT / "tools/SolidWorksSlot.ps1")),
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("refused", result.stdout)
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_two_clients_build_identity_and_abandoned_owner(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("A", "B"):
                (root / name).mkdir()
                (root / name / "beamng.cad.dll").write_bytes(name.encode())
            # Run against an isolated provider while leaving the workstation reservation untouched.
            helper = (ROOT / "tools/SolidWorksSlot.ps1").read_text()
            for scope in ("Machine", "User"):
                helper = helper.replace(f"[Environment]::GetEnvironmentVariable('BEAMNG_CAD_DEV_ROOT','{scope}')", "$null")
            (root / "SolidWorksSlot.ps1").write_text(helper)
            shutil.copyfile(ROOT / "tools/Invoke-WithSolidWorksSlot.ps1", root / "Invoke-WithSolidWorksSlot.ps1")
            env = dict(os.environ, BEAMNG_CAD_DEV_ROOT=temp, BEAMNG_CAD_RUN_ROOT=temp,
                       SLOT_COMMAND=str(root / "Invoke-WithSolidWorksSlot.ps1"))
            # The only stub is the workstation's CAD census. Locks, file sharing, process death,
            # nested reservations and receipt files use real Windows processes and handles.
            setup = """
            $ErrorActionPreference='Stop'
            function Get-Process {
                [CmdletBinding()]param([string]$Name,[int]$Id)
                if ($Name -eq 'SLDWORKS') {
                    if ($env:SLOT_TEST_FOREIGN) { Microsoft.PowerShell.Management\\Get-Process -Id $PID }
                } else { Microsoft.PowerShell.Management\\Get-Process -Id $Id }
            }
            """
            def args(command):
                return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", setup + command]

            def client(command, **changes):
                return subprocess.run(args(command), cwd=root, env=dict(env, **changes), capture_output=True,
                                      text=True, timeout=25)

            hold = """& $env:SLOT_COMMAND -Purpose first -BuildDirectory A -WaitSeconds 0 -Action {
                try { & $env:SLOT_COMMAND -Purpose nested -BuildDirectory B -Action { throw 'unexpected' } }
                catch { if ($_.Exception.Message -notmatch 'solidworks_build_mismatch') {throw} }
                try { [IO.File]::WriteAllText((Join-Path $env:BEAMNG_CAD_DEV_ROOT 'A/beamng.cad.dll'),'changed'); throw 'unlocked build' }
                catch [IO.IOException] {}
                [Console]::WriteLine('ready'); [Console]::ReadLine() | Out-Null
            }"""
            owner = subprocess.Popen(args(hold), cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True)
            try:
                ready = queue.Queue()
                threading.Thread(target=lambda: ready.put(owner.stdout.readline()), daemon=True).start()
                self.assertEqual(ready.get(timeout=10).strip(), "ready")
                state = client("& $env:SLOT_COMMAND -Status | ConvertTo-Json -Depth 4")
                self.assertEqual(state.returncode, 0, state.stderr)
                status = json.loads(state.stdout)
                self.assertEqual(status["status"], "reserved")
                self.assertEqual(status["lastReceipt"]["sha256"], hashlib.sha256(b"A").hexdigest())
                refused = client("& $env:SLOT_COMMAND -Purpose second -BuildDirectory B -WaitSeconds 0 -Action {throw 'entered'}")
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn("solidworks_slot_busy", refused.stderr)
            finally:
                owner.kill()
                owner.communicate(timeout=10)
            foreign = client("& $env:SLOT_COMMAND -Purpose second -BuildDirectory B -WaitSeconds 0 -Action {throw 'entered'}",
                             SLOT_TEST_FOREIGN="1")
            self.assertNotEqual(foreign.returncode, 0)
            self.assertIn("cad-running", foreign.stderr)
            wrong = client("& $env:SLOT_COMMAND -Purpose wrong -BuildDirectory B -ExpectedSha256 ('0'*64) -Action {}")
            self.assertIn("solidworks_build_mismatch", wrong.stderr)
            next_owner = client("& $env:SLOT_COMMAND -Purpose second -BuildDirectory B -WaitSeconds 0 -Action { 'acquired' }")
            self.assertEqual(next_owner.returncode, 0, next_owner.stderr)
            self.assertIn("acquired", next_owner.stdout)


if __name__ == "__main__":
    unittest.main()
