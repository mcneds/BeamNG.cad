# Universal ingester

## Current decision

Start with one production editor on the public Analytic Roadster. Its 33 components and 62 STL files give us a prepared fixture for offline development. The separate raw import test must reconstruct the engineering inputs from geometry, named references and reviewed properties. Only the fixture inventory has been checked.

## Next outcome

Exercise the seat-camera editor without SolidWorks. Save two valid heights on the same eligible component, reopen each project and verify the camera height change in generated output. Reject a stale project, a missing owner and an invalid height without changing the saved project. Keep native selection unavailable offline.

## Evidence and resumption

At 09f6944385f4a5b5aa675446747f2664a7c85ac0, the [Roadster capture](../../../../tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip) has SHA-256 `9500d0badab949890dc737992dffeaa6ce518df50b180d2bed67e532b907b759`. The [inventory check](procedure.md#roadster-inventory) matches all 36 suspension requests to the selected templates. All 18 left-side coordinates reflect across X = 0. The full definition contains 70 coordinate entries at 66 distinct positions. Four outer halfshaft ends coincide with hubs. These observations justify testing explicit reuse and mirroring. They grant no binding or calibration authority.

Run `python tools/campaigns/campaign.py resume universal` from the repository root and follow [the procedure](procedure.md). Begin with `ProjectWorkspace.SeatCamera.cs`, `VehicleConfiguration.SetSeatCamera` and the camera path in `full_vehicle_worker.py`. Check which dependencies force live CAD access before extracting the smallest shared control. If the saved edit cannot reach the worker, record the first failing boundary and verify its repair before expanding the editor set.
