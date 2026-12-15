# Universal vehicle authoring

[Architecture #26](https://github.com/mcneds/BeamNG.cad/issues/26) covers both hosts. [Offline editors #105](https://github.com/mcneds/BeamNG.cad/issues/105) establish the shared controls. [Universal import #111](https://github.com/mcneds/BeamNG.cad/issues/111) adds raw authoring and cross-host verification.

Resume from the [checkpoint](checkpoint.md). Use the [campaign workflow](../../README.md) for each independently reviewable decision. Record the revision, fixture identity, commands, observed results, failures and next discriminating check in the checkpoint with each decision. Keep run files outside Git. Work on copies in isolated development storage. Offline checks must leave the public fixture unchanged and run without launching SolidWorks or BeamNG.

## Delivery and acceptance

1. **Offline editor.** Trace the production control, saved project, validators, capture reader and worker. List which actions require live selection, retrieval or COM. Use a Windows STA test on a writable Roadster copy to drive the real editor through the cases in the checkpoint. Compare the generated camera displacement with the requested height difference after unit conversion. Check refused edits leave the saved bytes unchanged. Document a clean-checkout command and remaining native checks for contributors.
2. **Shared 3D workspace.** Reuse the offline executable for the standalone host. Separate the imported selection provider from SolidWorks selection and associative refresh. Evaluate the frame preview and reference skeleton for rendering and picking. Demonstrate selecting, hiding and highlighting components and picking named points with stable IDs in the tree and viewport. Exercise the same engineering panels and worker calls with both providers. Keep native commands explicitly unavailable when unsupported.
3. **Neutral import.** Start with one STL per body in assembly coordinates plus a CSV with columns `name,x,y,z`. Require explicit units, origin and oriented vehicle axes. Store the transform and stable occurrence and body identities in the project. Support axes from two ordered points and reject degenerate pairs. Record reviewed body grouping and physical properties with sources, including mass, density and inertia where required. A display mesh supplies neither joint ownership nor missing physical data.
4. **Point assignment.** Derive a fillable list from the selected templates, component tags, driveline and attachment requirements. Use the catalog and existing binding operations. Keep imported locations separate from engineering assignments. Offer exact-name proposals, arbitrary-name picking, explicit reuse and reviewed mirroring about a declared plane. Show the next unresolved request with its owner highlighted. Test an asymmetric corner, ambiguous names, missing points and foreign owners. Never merge coincident locations automatically.
5. **Reimport.** Save and reopen, reorder unchanged files, then replace a body and move a referenced point. Retain unambiguous unchanged bindings, flag stale or ambiguous owners for repair and invalidate dependent calibration. Check failed imports preserve the last valid project. Reject generation while required inputs remain unresolved.
6. **Production equivalence.** Build a redistributable raw example independently from the Roadster recipe. Keep prepared projects, bindings, frame receipts and calibration out of the raw inputs. Prepare and calibrate through the supported operations. Generate with the production worker. Pin producer versions, normalization rules and justified per-field tolerances before comparing resolved owners, reference coordinates, mass properties and generated vehicle physics with the independent benchmark. Report the first difference and its limit. Record native integration and physical qualification separately.
7. **Two-host regression.** Build shared and standalone code without SolidWorks interop, build the add-in with COM registration disabled and verify one shared engineering change in both hosts. Enforce the dependency boundary in CI. Maintain one handbook workflow with host-specific import, selection and refresh steps. Defer optional CAD exporters until the neutral route works.

## Point-entry comparison

Use the same configuration for both runs. First supply every coordinate explicitly. Then supply one suspension side and confirm mirrors, retaining explicit exceptions. Count supplied coordinate rows, manual assignment actions, reviewed proposals, unresolved requests and wrong owners separately. Require fewer supplied rows with identical resolved assignments and geometry, zero unresolved requirements and zero wrong owners. Include fixed mounts and driveline endpoints in the full-vehicle comparison. A smaller suspension list alone cannot establish whole-vehicle parity.

## Roadster inventory

Run this read-only check in Python from the repository root. The counts describe the prepared reference. They are not minimum input requirements for other vehicles.

```python
import hashlib, json, zipfile
from pathlib import Path

path = Path("tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip")
print(hashlib.sha256(path.read_bytes()).hexdigest())
with zipfile.ZipFile(path) as z:
    d = json.loads(z.read("definition.json"))
    print(len(json.loads(z.read("project.json"))["Components"]),
          sum(name.endswith(".stl") for name in z.namelist()))
catalog = json.loads(Path("beamng.cad/FramePipeline/template_catalog.json").read_bytes())
requests = [r["id"] for group in catalog["mvp_template_sets"] for option in group["options"]
            if option["id"] == d["templates"][group["id"]] for r in option.get("joint_requests", [])]
points = {f"{corner}.{key}": p for corner, group in d["hardpoints"].items() for key, p in group.items()}
assert sorted(requests) == sorted(points)
left = {k: p for k, p in points.items() if k.startswith(("FL.", "RL."))}
assert all(points[k[0] + "R" + k[2:]] == [-x, y, z] for k, (x, y, z) in left.items())
mounts = [p for group in d["fixed_mounts"].values() for p in group]
ends = [v[end] for group in ("halfshafts", "shafts") for v in d[group].values() for end in ("inner", "outer")]
rows = list(points.values()) + mounts + ends
print(len(points), len(left), len(mounts), len(ends), len(rows), len(set(map(tuple, rows))))
print(sum(v["outer"] == points[v["corner"] + ".hub"] for v in d["halfshafts"].values()))
```
