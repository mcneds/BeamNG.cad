# API Campaign goal prompt

Deliver and verify the three BeamNG.cad APIs on `feature/automation-api`. On every continuation, read the checkpoint, inspect the evidence for the active gate, and choose the next check that can change the decision. Keep a short evidence-linked insight log and publish verified progress to the private dashboard.

Close the goal when an engineer or agent can capture the intended SolidWorks assembly and configuration, close SolidWorks, build three final-drive ratios from that pinned capture, and record the same BeamNG scenario for each. Each recording must identify the revision and effective ratio observed in the spawned vehicle. Verify relocation, stale or missing inputs, wrong native context, cancellation and retry, add-in/CLI parity, and a same-model revision mismatch. Preserve historical receipts and keep the driving campaign independent.

## Resuming work

1. Open [the checkpoint](checkpoint.json), [the latest insights](key-insights.md), and the decision or run named by the active gate. Read the acceptance criterion before choosing the experiment. Check any recorded job identity before launching a replacement.
2. Record the fixture and pinned identities. Use the same input for control and trial. For a relocation check, deny original-input reads during generation. For native checks, record the application, configuration, vehicle instance and observed values applicable to that check.
3. Keep original logs in the development run. Carry the experiment through comparison and a recorded decision. Record a blocker with its specific failure and recovery operation. If work spans turns, record the run directory, process or session identity, and next check.
4. Update an insight when the evidence changes a decision. Publish changes through the [API checkpoint publisher](README.md#record-a-decision). Close the goal after all six milestone criteria and the workflow above have current evidence.
