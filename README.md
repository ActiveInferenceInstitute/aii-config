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

For numbering, install Pandoc and [aii-publish](https://github.com/ActiveInferenceInstitute/aii-publish) on your executable search path. If you have that sibling checkout, the following commands expose its locked environment to the indexer.

```sh
(cd ../aii-publish && uv sync --frozen)
PATH="$PWD/../aii-publish/.venv/bin:$PATH" uv run --frozen aii-config index \
  ../gnn-viz ../fep_formal > "$out/preview.json"
```

Check generated sections and substitutions before citing a number from the preview. The [cover guide](docs/covers.md) explains how to interpret `metadata.cover_source` and the paired `cover` and `cover_alt` flags, including a worked book example. Inspect the actual images, margins and accessible text in the final edition.

## Reuse the contract

- [Profile and extension rules](docs/profile.md) explain the claim boundaries.
- [Publication and software workflow](docs/workflow.md) links verified sources, figures and dependency reviews.
- [JSON Schema](src/aii_config/profile.schema.json) supports editors and other languages.
- [Contributor guide](AGENTS.md) describes checks and integration prerequisites.

[Apache License 2.0](LICENSE). Referenced editions and datasets keep their original licenses.

## Active Inference Skills

See the [repository skill bundle](skills/README.md) for portable procedures, pinned sources, and installation instructions.
