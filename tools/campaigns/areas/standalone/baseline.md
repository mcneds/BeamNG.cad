# Phase 0 dependency inventory

Reviewed [2c57678](https://github.com/mcneds/BeamNG.cad/commit/2c576786e16e7d69e86009a565508a3d97e0d124), including the standalone viewport in [#159](https://github.com/mcneds/BeamNG.cad/pull/159). This source inventory identifies where to start extraction. A clean installation still needs its own test.

## Execution and delivery

| Catalog host | No live context declared | Live context declared | First action |
| --- | ---: | ---: | --- |
| Headless | 26 | 3 | Trace the managed operations separately from the three Drive checks. |
| Standalone | 24 | 5 | Check distribution and runtime requirements individually. Eight entries across this row are repository-only. |
| SolidWorks | 0 | 32 | Separate retrieval, selection and measurement from reusable decisions before changing any host declaration. |
| BeamNG | 0 | 5 | Retain the live runtime boundary and verify the revision. |

Of 95 operations, the 26 headless entries with empty live context resolve to 20 Preparation and six FramePipeline managed entry points. The [add-in project](../../../../beamng.cad/beamng.cad.csproj) compiles both trees and references Xarial.XCad.SolidWorks. The three remaining headless operations are Python checks for spawn, scenarios and attachments with owned Drive sessions. No empty context guarantees a clean installation or sufficient source data.

The [button catalog](../../../../beamng.cad/UI/button_help.json) has 274 entries. Of 108 public controls, 55 target only headless operations, 45 only SolidWorks, six only standalone and two both headless and SolidWorks. The mixed pair reviews and opens companion workspaces. Keep native opening separate from review. The other entries comprise 94 planned and 72 interface actions. The [route inventory](../../../api_campaign/control-routes.json) groups 165 distinct control IDs into 86 rows. This is a separate inventory with overlapping IDs. Neither count measures tested desktop parity.

The [workspace project](../../../../beamng.cad/Standalone/Workspace.csproj) builds a Windows executable with linked editor and viewport sources. The [WiX package](../../../../installer/Package.wxs) makes the Addin feature mandatory, includes AddinFiles and registers the add-in. Phase 1 needs independent staging of the workspace, worker runtime, templates and dependencies, with registration confined to the optional native installation.

## First engineering boundary

| Path | Current responsibility | Preserve |
| --- | --- | --- |
| [SeatCameraEditor](https://github.com/mcneds/BeamNG.cad/blob/2c576786e16e7d69e86009a565508a3d97e0d124/beamng.cad/UI/SeatCameraEditor.cs) | Both hosts share the control. | Component identity, height in metres and Off. |
| [ProjectWorkspace](../../../../beamng.cad/UI/ProjectWorkspace.SeatCamera.cs) → [VehicleConfiguration](../../../../beamng.cad/Preparation/VehicleConfiguration.cs) | SetSeatCamera checks the component and height. Change locks, verifies the project hash and saves. The same file references ISldWorks and measures caliper faces. | Saved-project pin, companion restrictions, save checks, receipt and native measurement authority. |
| [Workspace](../../../../beamng.cad/Standalone/Workspace.cs) → [workspace.py](../../../../beamng.cad/Standalone/workspace.py) → [capture_variant.py](../../../../beamng.cad/FramePipeline/capture_variant.py) | WriteEdit requests a child capture. The Python adapter verifies a pinned snapshot and derives the change. | Immutable parent, snapshot and edit hashes, worker validation and missing-owner refusal. |

Test a small shared owner and height rule against both paths before moving project storage. Accept the endpoints 0 and 3 metres for valid owners. Exercise Off, missing owners, nonfinite and out-of-range inputs and stale pins. Compare accepted settings and refusal effects under each persistence contract. Keep Python validation for direct capture callers. The dependency check must reject a fixture that introduces a native reference. Continue the per-operation dependency review as each group migrates.

## Reproduce the inventory

Run this Python snippet from a checkout containing the reviewed commit. For a later comparison change the revision locally and keep this historical result intact. Inspect the linked build and installer declarations at the same revision.

```python
import json
from collections import Counter
from subprocess import check_output

revision = "2c576786e16e7d69e86009a565508a3d97e0d124"

def read(path):
    return json.loads(check_output(["git", "show", f"{revision}:{path}"]))

ops = read("beamng.cad/FramePipeline/api_operations.json")["operations"]
hosts = {op["id"]: op["host"] for op in ops}
assert len(hosts) == len(ops)
print(Counter((op["host"], bool(op["liveContext"])) for op in ops))
print("Repository only", [op["id"] for op in ops if op.get("location") == "repository"])
for op in sorted(ops, key=lambda row: row["id"]):
    if op["host"] == "headless":
        print(op["id"], op["entryPoint"], op["liveContext"])
buttons = read("beamng.cad/UI/button_help.json")
print(Counter(b["coverage"] for b in buttons))
print(Counter(tuple(sorted({hosts[k] for k in b["operations"]}))
              for b in buttons if b["coverage"] == "public"))
routes = read("tools/api_campaign/control-routes.json")["routes"]
print(len(routes), len({c for row in routes for c in row["controls"]}))
```
