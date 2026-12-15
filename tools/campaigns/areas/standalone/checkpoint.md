# Standalone BeamNG.cad

## Current decision

Phase 0 is in progress. At 2c57678, 26 headless operations declare no live session and enter code built into the add-in. The installer requires that add-in. Start with the seat-camera edit to test separation of engineering validation from native access. Independent installation remains unverified.

## Next outcome

Prove the seat-camera control and shared owner and height validation build and run without SolidWorks references. Exercise valid edits, Off, invalid heights, unknown owners and stale inputs. Reject a deliberate dependency leak and verify the add-in still builds with registration disabled.

## Evidence and scope

The [Phase 0 inventory](baseline.md) records the source revision, reproduction commands and two different persistence paths. The audit establishes packaging and source dependencies only. No shared extraction, clean installation, live CAD check or simulation has been accepted here.

Use the [Phase 0 goal and common checks](procedure.md#phase-0--application-ownership). [All seven milestone prompts](procedure.md) belong to this campaign. Desktop, automation, neutral authoring, native separation, simulation and distribution each need a separate product decision. Recheck the [Universal checkpoint](../universal/checkpoint.md) and [API checkpoint](../../../api_campaign/checkpoint.json) before selecting an implementation change.
