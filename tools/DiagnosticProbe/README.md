# Persistent diagnostic regression probe

The probe compiles the add-in's `Diagnostics/*.cs`, gated worker launcher, progress adapter, build storage and static package helper into a console executable. Windows runs the suite on .NET Framework 4.7.2, matching the production
target framework. Other hosts use .NET 8. Both compile with C# 8 and have no
SolidWorks, BeamNG, COM registration, or CAD fixture dependency.

Run the maintained regression suite from the repository root:

```bash
python -m unittest discover -s tests -p test_persistent_diagnostics.py -v
```

Set `DOTNET` to the SDK executable if it is not on `PATH`. Set
`REQUIRE_DIAGNOSTIC_PROBE=1` in CI to fail instead of skipping when no SDK is
available. Windows also needs the .NET Framework 4.7.2 targeting pack and a
compatible .NET Framework runtime. The optional
`DIAGNOSTIC_PROBE_FRAMEWORK=net8.0` override runs the portable host on Windows.
The harness selects only the required framework during restore and build, so
Linux does not restore .NET Framework reference assemblies.

Build output and temporary fixtures live under the ignored
`artifacts/persistent-diagnostics-tests/` directory.

The tests start independent writers and readers, forcibly terminate a writer
inside a native-call delegate, and check its on-disk state. They also cover live
lease protection, overlapping inspectors, admission orphan recovery, session and
segment retention, a real post-start write failure,
exception identity, strict export reconstruction, corrupt records, unrelated
files, and symbolic-link boundaries where the host permits creating links.
Handled failure and cancellation cases include native cleanup, cleanup exceptions,
terminal ordering, and recovery of older logs with telemetry after an operation's
terminal record.
Return-value checks reject inspection or serialization of private payloads and
verify that delegates finish on their caller's thread. Export tests also keep an
independent writer rotating throughout inspection, then stop it through a marker.

Windows cases use a disposable Python process to exercise actual job ownership,
abrupt host exit, progress callback failures and cooperative cancellation with
inherited pipes. A child sleeps past the grace period so the suite can check
that cancellation bounds the drain. The probe uses an isolated session and
never starts a default log in the user's profile.

After building the add-in with COM registration disabled, run
`tools/DiagnosticProbe/Test-SaveFailure.ps1` in Windows PowerShell with
`-AssemblyPath` pointing to the compiled DLL and `-WorkDirectory` naming
a new fixture folder. It makes a temporary file read-only during a failed
save and checks exception identity, retained bytes and diagnostic attribution.
See the [coverage and qualification record](audit.md).

The `hold` and `inspection-hold` commands intentionally wait forever. The Python
harness owns their processes and terminates and reaps them in cleanup, including
failed assertions.
