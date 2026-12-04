# Architecture campaign checkpoint

## First action from shared main

Run `git cat-file -e HEAD:beamng.cad/FramePipeline/harness_jobs.py` and check for `beamng.cad/UI/ButtonHandbook.cs`. At setup base `8a255f1`, both implementation owners are absent. They come from the API integration history in workstation-local main `b24cdce`. This setup PR registers the campaign and can land independently.

The first two implementations already exist together on the owner's **local** branch `architecture/engineering-contracts`, in commits `1a5f246` and `e6a17d9`. On the originating clone, inspect `git diff b24cdce...architecture/engineering-contracts -- beamng.cad tools/generate-action-buttons.py tests` and read that branch's campaign checkpoint for evidence. A fresh clone will need the maintainer to make the prerequisite API history and the implementation available before it can integrate this slice. The implementation is held for separate publication at the owner's request.

## Next decision

Once the owners are present on shared main, reconcile the verified changes against them. Run the native four-mount Capture fixture and the verified-plan submission tests on that revision. Record the implementation PR and landed SHA here. The next engineering candidate is the distinction between an editable limit strap and a project-validated strap with current mounts.
