# Which statements survive a change in the observation law?

The [Homeward example](../examples/homeward.json) records a first observation before the salmon moves. The cue is marine water with a faint odor. The agent puts 3/4 of its prior mass at sea and 1/4 at the outlet. The other 24 states have zero prior mass. The environmental process starts at sea and keeps its reference sensor throughout this comparison.

| Agent sensor | Likelihood at sea and outlet | Predictive probability | Posterior at sea and outlet |
| --- | --- | --- | --- |
| Reference | 9/16, 3/32 | 57/128 | 18/19, 1/19 |
| Uninformative odor | 3/16, 1/32 | 19/128 | 18/19, 1/19 |

For each state multiply its prior by its cue likelihood. Sum those weights to obtain the agent's predictive probability. Divide each weight by that sum to obtain the posterior. Scaling both likelihoods by a third cancels in the posterior and adds ln 3 nats to surprisal. The process assigns probability 9/16 to this cue at sea in both cases.

The converse can fail too. Change the prior to 1/25 at sea and 24/25 at H3 cell 88281cadb3fffff. Its reference likelihood is 1/64. The two sensors give evidence 3/80 in both cases. The posterior changes from (3/5, 2/5) to (1/5, 4/5). The [regression tests](../tests/test_conditioning.py) exercise both directions.

## Run the three checks

From the checkout root, with the repositories beside it, run these commands. The first works offline without other checkouts.

```sh
uv run --frozen aii-config check examples/homeward.json
set -- ../fep_formal ../GEO_INFER ../Generalized_Notation_Notation ../Active_Inference_Ontology
uv run --frozen aii-config verify examples/homeward.json "$@"
uv run --frozen python examples/replay_homeward.py "$@" > homeward-replay.json
```

1. **Arithmetic.** The first command checks the contract and exact fractions. The weak case must have `same_posterior: true`, `same_evidence: false` and ratio `1/3`. It checks the supplied support and one likelihood row. It cannot establish that an omitted cell has zero mass.
2. **Provenance.** Verification checks five pinned Git blobs and a published ontology term. A different checkout head is reported separately. Neither command runs project code.
3. **Replay.** Review the [example driver](../examples/replay_homeward.py) and the two source files named by the profile first. The driver requires Node.js on PATH. It checks fixed SHA-256 digests before executing the GEO dashboard calculation and the FEP Formal worksheet. It reconstructs the weak law from the GNN export by retaining each habitat marginal and applying odor weights (1/2, 1/4, 1/4). The worksheet independently recomputes evidence, support and posterior and checks the saved frame to absolute tolerance 1e-12. The result records runtime versions and both outputs.

The experiment covers cue index 1 at the first observation. A later forecast, a policy ranking, a Lean proof or a replay of the entire simulation needs separate evidence. The other dashboard fields are retained for inspection. Compare results only under the stated assumptions.

## Exchange another example

Use the optional `aii.conditioning/v1` extension in the [profile schema](../src/aii_config/profile.schema.json). Reference a work and model, name the observation and supply positive prior support in a fixed state order. Give each case an identifier, its sensor law, the likelihood row on that support, the predictive probability and the ordered posterior. Write all probabilities as reduced nonnegative fractions or 0 and 1. The first case is the baseline. List the producing sources, entry points and methods. Keep other measurements under their own extension keys.

The report hashes the extension key, revision map and complete extension together as a compact UTF-8 JSON array with object keys sorted. A changed input or revision invalidates reuse of a prior replay against the new record. A matching digest identifies the comparison and cannot establish authorship or scientific certification. Preserve earlier profiles with their original receipts.
