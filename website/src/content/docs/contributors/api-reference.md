---
title: Maintain the API and button references
description: How to document a public operation and connect a SolidWorks control to its handbook entry.
---

The [automation reference](../../reference/automation-api/) renders the shipped operation catalog. Add the operation ID, execution host, accepted provenance, inputs, resulting receipt and maintained entry point with its compatibility fixture and failure check. Record the observed revision and native execution mode for a runtime claim. Keep exploratory operations in the campaign wishlist until a caller and fixture exercise them.

The [button index](../../reference/add-in-buttons/) renders the same control descriptions embedded in the add-in. Each entry in `beamng.cad/UI/button_help.json` has a stable handbook anchor, caption, workspace group and description. Describe which selection or artifact the action consumes and what it changes. Give a dynamic caption a stable control name. Preserve the anchor when renaming a button.

When an engineering action has a public counterpart, list its catalog IDs on the button entry and exercise both routes against the same fixture. Navigation and dialog actions can link to their handbook entry directly. Track uncovered engineering commands by their decision and owning layer. Add native selection and document-switch checks for CAD commands and revision or instance mismatch checks for runtime commands.

Start with the capture, build and test commands shared across clients. Then promote component, joint and driveline edits by workspace. For each edit, specify the expected document and configuration, stable selection IDs, mutation or preview behavior, and the fixture that detects a wrong result. The button index marks pending counterparts individually. Each public operation links back to the controls that use it.

Review changes in this order.

1. Inventory new and renamed controls, including dynamically created buttons and toolbar actions.
2. Update the shared descriptions, stable anchors and operation mappings.
3. Check hover, F1 and copying the link on the affected SolidWorks surface.
4. From `website/`, run `node scripts/api-reference.mjs --write` to refresh the standalone website extract. Run the button reference tests, build the handbook, and verify the rendered anchors before publishing.
