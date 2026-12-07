# First workflow proposed for implementation

An engineer selects the intended assembly configuration in SolidWorks, captures a calibrated baseline once, closes SolidWorks, builds three final-drive ratios, and records the same short BeamNG scenario for each. The engineer can trace each recording back to the loaded package, the effective ratio, and the original capture. The slice is complete when this works through all three application boundaries.

## 1. Publish one reusable capture

Start at `beamng.cad/UI/ComponentWorkflow.cs`. Its worker invocation writes a temporary project JSON and supplies the source-project path. Inventory the actual inputs opened by the vehicle build, including sidecar files reached through other files. Define a versioned snapshot manifest for this build. Record the source configuration, resolved device and joint identities, frame and mount inputs, and hashes of the files needed offline. Keep the saved vehicle project as the authoring entry point. Copy mutable inputs into the capture or resolve them through a verified immutable artifact reference. Publish only after all referenced files verify.

**Acceptance.** Read the same fixture from C# and Python, relocate it, and validate it with the original input directory unavailable. An unsupported version, changed file, or missing capture identifies the affected input and recovery action. Opening an existing project preserves its historical receipts. A live add-in check verifies the intended assembly and configuration before publishing.

## 2. Build three revisions with SolidWorks closed

Expose validation and variant building through a JSON CLI. Feed the existing component and full-vehicle workers. Use the authored reduction device ID and its supported ratio parameter. Follow the established driveline and mount checks to determine whether the calibrated frame is reusable. Record the effective ratio and parent capture in each result. Start fresh-capture handling with an actionable diagnostic naming the required native operation.

**Acceptance.** Three distinct valid ratios produce three separately verifiable packages from one capture. Inspect the emitted drivetrain as well as the receipts. A mount-incompatible input reports the required rebuild or recapture. Cancellation and retry preserve earlier completed packages. Running a variant through the add-in and CLI with equivalent resolved inputs produces equivalent physics and effective parameters.

## 3. Record what BeamNG actually loaded

Start with the spawn and recorder hooks in `dependencies/cad-calibration/Test Harness/frame_harness/lua/session_bridge.lua` and the evidence reader in `beamng.cad/FramePipeline/verification_receipts.py`. The bridge currently compares the model name on spawn. Carry a package-specific revision marker into the loaded vehicle, bind it to the immutable package receipt at build time, and read it from that instance. Include instance identity, effective ratio, units, coordinate/sign conventions and simulation time base in the run evidence.

**Acceptance.** Load two revisions with the same model name in succession. A request for B while A remains active must produce a mismatch and leave B without a passing run. Then record each sweep revision and join the telemetry to its observed revision. Record build completion, recording completion, numerical acceptance and physical qualification separately. A short scenario establishes recording and identity only unless scored against explicit acceptance criteria.

## Delivery order

Land the contract fixture and relocation check first, then the native publisher, offline variant command, and runtime identity check in independently reviewable changes. Confirm the full workflow on an isolated native profile. Persistent services, automatic dispatch into a connected add-in, MATLAB, MCP, live tuning, and the in-game UI can consume these operations as their use cases are implemented.
