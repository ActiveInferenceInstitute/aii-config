# Identity, evidence and extensions

## How two equations can share a term

Use a pair of identifiers, work and statement, for a particular equation. The work is an edition-specific key. The statement is a local source anchor. A printed number can change between builds. The concept identifier belongs to the [Active Inference Ontology](https://github.com/ActiveInferenceInstitute/Active_Inference_Ontology).

| Work and anchor | Question | Scope of the example |
| --- | --- | --- |
| fep / eq:eq_VFE_functional | What lower bound follows from a nonnegative remainder? | The cited Lean theorem takes the posterior and the nonnegative surprisal as inputs. |
| gnn / eq:vfe | How does a trial belief explain a given observation? | A fixed observation gives the complexity minus accuracy form under the stated support assumptions. |
| gnn / eq:efe | Which policy has the lower predictive score? | The horizon, score sign, predictive law and positive preferences matter. |
| gnn / eq:gfe_future | How does the candidate future law enter the objective? | This is one finite future contribution. State complexity depends on the candidate and the prediction. |

A symbol alone is ambiguous. The GNN state-space example also uses F as a linear transition matrix. Match the statement, model and assumptions before comparing quantities. The table does not assert numerical identity between these four expressions.

## Declare the assumptions of an energy trace

The optional statement `identity` supplements `assumptions` (the explanation for readers) and does not change the work or statement ID. It records:

- `role`: `variational-bound`, `fixed-observation`, `policy-score` or `generalized-future-contribution`. The last role identifies a contribution, not the complete generalized objective.
- `conditioning`: the names of variables or supplied inputs that specify the evaluation. A fixed-observation trace includes `observation`, not `policy`. A policy score includes `policy` and can also declare past observations.
- `horizon`: a nonblank description of the planning scope, required for a policy score or generalized future contribution and absent otherwise. The example declares a symbolic scope without assuming a specific number of steps.
- `preference`: a convention identifier, required for a future role and set to `not-applicable` for the other roles.
- `support`: the names of the declared support requirements or preconditions.

Use shared identifiers for the same inputs, convention and support requirements. Conditioning and support lists are compared without regard to order. Omit `identity` when the meaning is unknown or has not been recorded; the trace reports `identity.status: unassessed`. When supplied, the object must satisfy the same rules in the schema and both CLI commands.

`trace_comparisons` compares the declarations for pairs with the same ontology term. Missing identity on either side gives `unassessed` and no list of differences. Any difference gives `assumptions-mismatch` and lists the fields that prevent comparison on the declared basis. `declared-assumptions-match` means only that the structured declarations agree; review the prose, actual models and realized horizons separately. Different ontology terms are not paired.

## What a verification run establishes

1. The installed Draft 2020-12 schema checks types, the allowed properties, source paths and profile version. The CLI rejects duplicate JSON keys and duplicate identifiers in the same scope.
2. Verification reads the named objects from the local Git database. It checks every referenced file digest and reports checkout heads that differ from the pins. Repository names identify supplied folders. Source authentication and upstream review remain the responsibility of the caller.
3. A statement needs a published term and exactly one matching anchor in its declared source. The check recognizes a Markdown identifier or a TeX label by text. It cannot distinguish a quoted code example from an active declaration. Inspect the renderer index too. `source_anchor` is `unchecked` in `check` and `verified` after a successful `verify`. This evidence is separate from assumption comparison: `mathematical_equivalence` remains `unassessed` even when two anchors verify and their declarations match.
4. A resolved GNN entry must agree with the term. An absent or unresolved entry returns an explicit gap. Treat that state as a hold on interoperability claims. A theorem locator checks source spelling only. Record the toolchain, build result and exact assumptions before claiming proof coverage.
5. [Cover discovery](covers.md) checks a selected YAML or JSON image and its own alternative text. Confirm the image exists, inspect contrast, measure the rendered margins and check access to the underlying data.

## Extending the contract

Use an optional extension key such as `lab.measurements/v1`. Store an object with its own versioned documentation and examples. The CLI reports all extension keys it leaves uninterpreted. Require a validator and a test fixture for every extension used to justify a scientific claim. Propose a core change when two independent producers can exchange the same data without losing meaning.

The [conditioning extension](conditioning.md) checks one named observation across two or more sensor laws. Other extensions remain visible under `uninterpreted_extensions`.

Keep the profile family under `aii-config/v1` until a breaking change requires a new major version. Pin the schema file by revision when archiving an edition. The schema URL on main is a discovery location.
