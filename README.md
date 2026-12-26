# aii-config

Locate an equation across editions, trace it to a specific Git revision and see which assumptions travel with it. The [two-work profile](examples/energies.json) connects two presentations of variational free energy in FEP Formal and Generalized Notation Notation (GNN). Each work retains its own statement IDs. A separate ontology term makes comparison possible.

## Choose the evidence you need

| Question | Command | What to inspect |
| --- | --- | --- |
| Is the profile well formed? | `check` | Work IDs, statement records and uninterpreted extensions |
| Do the referenced sources match? | `verify` | Commit and file digests, anchors, term mappings and theorem locations |
| What could go into a manuscript? | `audit` | Committed chapter order, cover metadata and excluded entries |
| How would the statements be numbered? | `index` | Chapter digests, section titles and formalism counters from aii-publish |

## Start with the bundled profile

Use Python 3.11 or later and [uv](https://docs.astral.sh/uv/). Run these shell commands from the checkout root. This first check needs no sibling repositories.

```sh
uv sync --frozen
out=$(mktemp -d)
uv run --frozen aii-config schema > "$out/profile.schema.json"
uv run --frozen aii-config check examples/energies.json
```

Expect two works, four traces and `verified_blobs: 0`. The trace records distinguish a fixed observation, a policy score and one contribution to a generalized future cost. The printed equation number is deliberately absent.

## Compare two observation laws

Run `uv run --frozen aii-config check examples/homeward.json`. Both agents reach the same posterior, yet one assigns the cue only a third as much probability. The [conditioning guide](docs/conditioning.md) walks through exact arithmetic, pinned sources and an optional cross-language replay.

## Check the actual sources

For this example, place local Git clones of [the ontology](https://github.com/ActiveInferenceInstitute/Active_Inference_Ontology), [GNN](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation), [FEP Formal](https://github.com/ActiveInferenceInstitute/fep_formal) and [gnn-viz](https://github.com/ActiveInferenceInstitute/gnn-viz) beside this checkout. Use the directory names below. Each clone needs the commit listed in the profile. A shallow clone may lack that history.

```sh
uv run --frozen aii-config verify examples/energies.json \
  ../Active_Inference_Ontology ../Generalized_Notation_Notation ../fep_formal ../gnn-viz
```

Expect **six verified blobs**. A newer checkout appears under `different_checkout_heads`. Verification still reads the pinned revision. The ontology publishes generalized free energy, but the example’s GNN label has no resolved entry in that export. An `unresolved` result can coexist with a successful command. Keep that gap visible in any interoperability claim. A theorem locator alone cannot certify a proof. Replay it in its Lean project.

## Preview an edition

Use trusted checkout roots. Both discovery commands read committed HEAD, so working edits are excluded. Use the output directory from the first example.

```sh
uv run --frozen aii-config audit ../gnn-viz ../fep_formal > "$out/sources.json"
```

Check `disposition` and `sources` against the local renderer. Discovery recognizes numbered chapters, S supplements, nested sections and component manuscripts. Retained PDFs and unfamiliar layouts receive separate dispositions. Only regular Git files supply chapters, metadata or retained PDFs. Entries such as symlinks (mode `120000`) appear in `excluded_entries` and never count as second chapters.

For numbering, install Pandoc. [aii-publish](https://github.com/ActiveInferenceInstitute/aii-publish) is a pinned dev dependency, so `uv sync` installs its executable into this project's environment. If you prefer a separate sibling checkout, put that executable on your search path instead.

```sh
uv sync --frozen
uv run --frozen aii-config index \
  ../gnn-viz ../fep_formal > "$out/preview.json"
```

Check generated sections and substitutions before citing a number from the preview. The [cover guide](docs/covers.md) explains how to interpret `metadata.cover_source` and the paired `cover` and `cover_alt` flags, including a worked book example. Inspect the actual images, margins and accessible text in the final edition. Git and renderer subprocesses each have a 60-second deadline. Set `AII_CONFIG_SUBPROCESS_TIMEOUT` to a finite positive number of seconds to override it. Output is capped: 16 MiB per stream for regular commands and 256 MiB per stream for Git blob reads. The preview index file is also capped at 16 MiB.

## Reuse the contract

- [Profile and extension rules](docs/profile.md) explain the claim boundaries.
- [Publication and software workflow](docs/workflow.md) links verified sources, figures and dependency reviews.
- [JSON Schema](src/aii_config/profile.schema.json) supports editors and other languages.
- [Contributor guide](AGENTS.md) describes checks and integration prerequisites.

[Apache License 2.0](LICENSE). Referenced editions and datasets keep their original licenses.

## Distribution versions

The package uses the UTC release date. Git tags use `vYYYY.MM.DD` and Python metadata omits leading zeros. Further releases on the same day append `.1`, `.2` and so on. For example, the tag `v2027.01.04.1` corresponds to Python version `2027.1.4.1`. Earlier tags and published artifacts retain their original identities.

The profile schema, source revisions, statement identifiers and referenced tool versions change independently. Compare both the profile and its source digests when upgrading.

## Active Inference Skills

See the [repository skill bundle](skills/README.md) for portable procedures, pinned sources, and installation instructions.

## Check portability across several manuscripts

Install Pandoc; after `uv sync`, `uv run` provides the pinned `aii-publish`
executable that supports `--check --diagnostics`. Use each repository's actual
checkout path.

```sh
uv run --frozen aii-config index --preflight ../fep_formal ../Generalized_Notation_Notation
uv run --frozen aii-config index --require-labels ../Active_Fedference ../active_inference_language_model
```

Plain `index` retains the v1 output. Each opt-in command emits
`aii-config/index-v2`, with the same preview index when available, committed
source paths, SHA-256 digests, and a separate `preflight` record per work.
The two passes use the same files, bytes and order. A native definition can
appear in a usable intermediate tree while the portable check reports
`native-adapter`. Read its `source` path and `kind` to select a native
renderer. Keep native definitions and preambles intact.

A report with `--preflight` returns 0 when the batch completes, including
works with findings. With `--require-labels` the command also checks label
coverage and returns 1 after printing the whole batch if any work has a
finding or its preview failed. Reader and invocation errors, including
a subprocess timeout, return 2 without printing a partial report.
Check for `no-sources`, `unresolved-reference`, `missing-label`,
`processing-error` and `preview_error` before distributing an edition.
An older publisher without the diagnostic protocol yields a processing
error. A passing preflight leaves the rendered layout and the scientific
claims for separate review.
