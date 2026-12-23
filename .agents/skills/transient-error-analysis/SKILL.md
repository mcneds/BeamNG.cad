---
name: transient-error-analysis
description: Explain or compare vehicle and component responses over time in BeamNG recordings, plots, footage and reference traces. Use for unexplained dynamic gate failures, near misses or regressions, even when only a peak or RMS score is reported. Also use for lag, spikes, overshoot, rebound, settling, drift, offsets or disagreement between sides or repeats, even on a passing run.
---

Start with the decision the discrepancy could change. If all you have is a score, follow it back to the deciding channel, run and time window. Check the saved evidence before changing parameters or requesting another recording. If the samples are missing, identify the gap and limit the diagnosis to what the evidence supports. Skip routine status checks, straightforward passes, static checks and recorder failures with no usable signal.

Recover the exact channels, configuration, sign, units, clock, and datum. For a graph from a video or report, reproduce a plotted value before diagnosing it. Render and **look at** the overlay and signed residual for paired traces. For a single trace, plot the response against the measured input or mark the relevant threshold. Align panels and axes across sides and repeats. Mark physical events from the input or geometry, such as wheel entry, crest, exit, brake demand, or steering release. Inspect the quiet window before the event too.

Describe the feature that drives the decision. For timing, compare corresponding landmarks and estimate a bounded delay on one event or repeat. Keep that delay fixed on the opposite side or a held-out repeat. Report unshifted error alongside the timing-adjusted result. Check event arrival at matched distance or measured input before attributing a clock-time lag to component dynamics.

For a long tail, report its signed mean and slope over a stated window. Compare a matched flat, coast, or unloaded control when available. For rebound or a sampled stop, inspect adjacent samples, peak reversal and settling. Distinguish a persistent offset, drift, amplitude error and timing error where the data resolve them. Choose metrics that distinguish the live explanations.

Report the evidence-linked finding, whether it transfers to the other side or repeat, and the next comparison it changes. Preserve frozen qualification scores. If two explanations remain plausible, name the input or channel that would separate them. During the Mochi campaign, record the finding and next comparison in the existing checkpoint.
