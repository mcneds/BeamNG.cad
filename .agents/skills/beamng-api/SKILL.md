---
name: beamng-api
description: Implement or review BeamNG.cad automation operations that cross the SolidWorks capture, headless build, or BeamNG runtime boundary. Use for API contracts, adapters, and their compatibility fixtures.
---

# BeamNG.cad automation API

Use the [three-layer architecture spec](../../../tools/api_campaign/architecture-spec.md) for message direction, harness migration and the criteria for promoting development tools. Discover implemented operations through `vehicle_capture.py describe`. Record uncovered reusable capabilities in the [versioned wishlist](../../../tools/api_campaign/wishlist.json), with a stable ID, consumer, direction, inputs, output and falsifiable acceptance check. Verify the operation and migrate a real caller before marking it available.

Start with the engineer's action and the result they need to trust. For the proposed first workflow, read [the implementation brief](references/first-workflow.md). Check the current [architecture map](../../../ARCHITECTURE.md) and follow the existing caller into the worker before designing a new operation.

For API campaign work, use the [goal and continuation procedure](../../../tools/api_campaign/GOAL.md), [architecture checkpoint](../../../tools/api_campaign/checkpoint.json) and its referenced evidence. Record and publish decisions using the [campaign procedure](../../../tools/api_campaign/README.md). The driving campaign has its own checkpoint.

| Who can establish the fact? | Where the operation belongs |
| --- | --- |
| SolidWorks can resolve a native reference against the active assembly and configuration. | The add-in captures on the owning thread and publishes resolved, serialized inputs. Keep live CAD objects and local rebinding details inside the native boundary. |
| Saved inputs suffice to validate, plan, or build. | The headless workflow calls the existing compiler, frame compatibility rules, and package writer. Let the add-in and automation clients share the operation. Describe required artifact kinds, versions and accepted provenance so eligibility can be checked before launch. |
| Only the spawned vehicle knows what it loaded or applied. | The runtime adapter observes the active instance and reports its revision, effective settings, and recording. The headless layer compares these with the request before attaching evidence. |

Trace identities across the boundary you change. Resolve mutable project selections once at submission. Use authored device IDs for overrides and immutable artifact identities for inputs and results. Check how existing readers use receipts before changing them. For example, verification can update a build receipt after packaging. Pin immutable package content independently of that update.

Exercise the normal caller and the failure that would let it accept the wrong result. A capture boundary needs a wrong-configuration check, an offline builder needs a relocated snapshot, and a runtime identity change needs two different revisions of the same model. Report exactly which native or offline checks ran.

Keep API development in its own branch and worktree. Give native experiments their own profile and output directory. Coordinate access to a shared SolidWorks or BeamNG session with the campaign owner before using it. Keep BeamNG.tech and BeamNGpy optional development tooling.
