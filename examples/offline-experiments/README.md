# Synthetic offline experiment inputs

These CSV samples, mappings and experiment declarations are analytic test fixtures
recovered from the original offline experiment implementation. The tiny panel
capture and control samples under `tests/fixtures/offline-experiments/` are also
synthetic. They contain no team CAD or physical vehicle recordings and use the
repository's GPL-3.0 license.

The numeric reference demonstrates an affine response and an explicit timestamp
offset. It is not a prediction of Mochi or the synthetic roadster's dynamics.
Generated MCAP files contain the same synthetic samples as the CSV. Any test that
uses a `physical` provenance declaration labels synthetic bytes to exercise refusal
and qualification boundaries; it is not evidence of a physical test.

See [the workflow instructions](../../tools/api_campaign/offline-experiments.md)
for commands, expected errors, the complete vehicle option and evidence limits.
