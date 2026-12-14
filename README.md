# aii-config

A work needs stable identifiers even when a new equation changes its printed numbers. This package binds the identifiers to Git revisions, file digests and scientific assumptions. It also inventories manuscript layouts without modifying the repositories.

## Try the two-work profile

Use Python 3.11 or later and uv. Run the commands from this checkout.

```sh
uv sync --frozen
uv run --frozen aii-config schema > /tmp/aii-profile.schema.json
uv run --frozen aii-config check examples/energies.json
```

[The example](examples/energies.json) connects two presentations of variational free energy, one in FEP Formal and one in Generalized Notation Notation. It also includes the expected policy score and a finite future contribution to generalized free energy. The author, affiliation, assumptions, optional Lean theorem and data sources have separate fields.

With the four public checkouts beside this repository, verify all referenced blobs. Each clone must contain the specified commit. A newer default branch is fine.

```sh
uv run --frozen aii-config verify examples/energies.json \
  ../Active_Inference_Ontology ../Generalized_Notation_Notation ../fep_formal ../gnn-viz
```

Expected results include two works, four statement records and six verified blobs. The ontology publishes the term for generalized free energy. Its GNN label lacks a resolved entry in the pinned export. This gap stays visible. A matching theorem name checks the location of a claim. Replaying the proof still requires Lean and its original project.

## Add a repository

Pass each trusted Git checkout explicitly. Discovery reads committed files, leaving local edits untouched. The audit lists candidate source order, title, subtitle and evidence for a cover image and alternative text.

Only regular files in the committed tree supply chapters, metadata or retained PDFs. Both `audit` and `index` list other entries under `excluded_entries` by path and Git mode. A symbolic link (`120000`) is never followed or counted as a second chapter. Review the canonical chapter order if a project uses aliases.

```sh
uv run --frozen aii-config audit ../gnn-viz ../fep_formal > sources.json
```

For a numbering preview, install [aii-publish](https://github.com/ActiveInferenceInstitute/aii-publish) and Pandoc on the executable search path. Use one entry per work and check the proposed order against the local renderer.

```sh
uv run --frozen aii-config index ../gnn-viz ../fep_formal > preview.json
```

The preview includes a source digest for every chapter and a section and formalism index. Review generated sections and substitutions before using any number as a published locator. The discovery rules cover numeric Markdown chapters, S supplements, nested sections and component manuscripts. They report retained PDFs and unfamiliar layouts separately.

- [Profile contract and verification limits](docs/profile.md)
- [A reproducible publication and software review](docs/workflow.md)
- [JSON Schema for editors and other languages](src/aii_config/profile.schema.json)
- [Contributing and tests](AGENTS.md)

Apache License 2.0. Each referenced edition and dataset keeps its original license.
