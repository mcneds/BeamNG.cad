# Maintaining engineering contracts

Start at the relevant owner in ARCHITECTURE.md. Choose a real caller that can currently construct an invalid value or skip a required check. Record the engineering consequence and a fixture that exposes it.

1. Put the invariant at the narrowest production boundary that can establish it. Require known inputs in the constructor. For CAD state, file contents or live runtime identity, let the owner validate those facts and issue a value that the next operation requires. Recheck mutable external facts at use.
2. Keep saved data and transport formats compatible. Decode them at the boundary. Give failed validation an actionable reason. Route each maintained caller through the same owner.
3. Exercise the normal entry point and the cheapest counterexample that used to succeed. Use an independent fixture for behavioral parity. Identify which checks need live CAD or Drive and retain their receipts.
4. Update the architecture map and the nearest contributor or agent instructions. Point at the owner and the fixture. Keep engineering rules in the implementation.
5. Record the decision, revision, checks, uncovered behavior and next outcome in the checkpoint. Revisit a boundary when a new caller, defect or duplicated check demonstrates a need.

## Initial sequence

- Bind Components Capture to its registered engineering action and verify the hover, handbook destination and native owner.
- Require package-verified planning at vehicle job submission. Preserve historical plan JSON, duplicate requests, and executor-side checks.
- Separate a limit strap being edited from one accepted by the owning project. Exercise a stale mount and a saved legacy project.
- Assess the next boundary using an actual use, starting with the distinction between completed recording, accepted score and physical qualification.

For Python worker changes, register the executable under its owner in [scenarios](scenarios.json). Include direct host adapters as well as command-line programs. Use [worker admission tests](../../../../tests/test_engineering_contracts.py) for registration refusals and the caller's own fixture for the actual handoff.

For repeat credit, run [vehicle scoring contracts](../../../../tests/test_vehicle_scoring_contracts.py) and the [independent recording client](../../../../tests/fixtures/architecture/vehicle_score_refusal.py) against source and the staged bundle. Check both completed failed scores and successful scenario scores. A synthetic run grants no native acceptance.

For configuration changes, run [project revision](Test-ProjectRevision.ps1) and [brake contact](Test-SavedBrakeContact.ps1) against the compiled DLL. Include direct changes to a loaded draft and confirm the original file survives refusal. The [managed owner fixture](../../../../tests/test_managed_engineering_contracts.py) exercises strap resolution, mutation and reuse. Keep live occurrence checks in the [native strap fixture](../../../../tools/LimitStrapFixture.cs).

For admission changes, follow the [registration guide](audit.md#adding-a-contract). Run the [compiled refusal fixture](../../../../tests/test_engineering_contracts.py) on Windows and inspect the actual add-in DLL. Verify the consuming workflow separately. For linked opening, run `tools/Test-CompanionState.ps1` against the built assembly to check saved links and preserve the native acceptance queue for real document activation.
