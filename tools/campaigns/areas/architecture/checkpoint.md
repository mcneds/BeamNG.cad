# architecture

Enforce engineering invariants in production boundaries, verify them independently and route contributors to their owners.

## Current decision

The engineering-contracts branch already binds Components Capture to `component.captureMountPoints` and requires a `VerifiedVehiclePlan` at vehicle job submission. Implementation commit `1a5f2463ec3c88aeb8d93a54881e262b63b6ec16` contains both contracts and their fixtures. Its follow-up `e6a17d9` covers sweep child submission and malformed action catalogs. At registration, shared main `8a255f1` contains neither implementation nor the prerequisite button handbook and harness job modules.

Run `git cat-file -e HEAD:beamng.cad/FramePipeline/harness_jobs.py` and check for `beamng.cad/UI/ButtonHandbook.cs`. At setup base `8a255f1`, both implementation owners are absent. They come from the API integration history in workstation-local main `b24cdce`. This setup PR registers the campaign and can land independently.

The first two implementations already exist together on the owner's **local** branch `architecture/engineering-contracts`, in commits `1a5f246` and `e6a17d9`. On the originating clone, inspect `git diff b24cdce...architecture/engineering-contracts -- beamng.cad tools/generate-action-buttons.py tests` and read that branch's campaign checkpoint for evidence. A fresh clone will need the maintainer to make the prerequisite API history and the implementation available before it can integrate this slice. The implementation is held for separate publication at the owner's request.

## Next outcome


With the prerequisite commits available, fetch `origin/main` and compare it with the implementation and its parent. Start with `git diff --name-status origin/main 1a5f246^ -- beamng.cad/UI/ButtonHandbook.cs beamng.cad/UI/button_help.json beamng.cad/FramePipeline/harness_jobs.py beamng.cad/FramePipeline/sweep_jobs.py tests/test_button_reference.py tests/test_harness_jobs.py`. Use `ARCHITECTURE.md` and the current callers on shared main to locate any renamed owners. Read the two implementation diffs to identify which invariant each owner already enforces.

If a prerequisite is missing, record its owning change and propose the smallest independently testable prerequisite from shared main. When the owner exists, exercise the current caller and its refusal case. Propose a single contract change only if that check exposes a gap. If it passes, record the revision and fixture and advance to the next unresolved boundary in the procedure.

After integration, publish the native four-mount Capture and verified-plan submission decisions on that revision. The next candidate is the distinction between an editable limit strap and a project-validated strap with current mounts.

Acceptance: An ordinary caller cannot bypass the migrated contract; fixtures exercise success, refusal and compatibility; contributor routing identifies its owner.
