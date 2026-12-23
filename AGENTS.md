# Working on aii-config

## Choose the contract you are editing

- For a profile field, update the [schema](src/aii_config/profile.schema.json), [validator](src/aii_config/profile.py) and [example](examples/energies.json) together. Keep IDs unique within each work. Treat an unresolved GNN label as a recorded gap and a conflicting resolved term as an error.
- For source discovery, start in [audit.py](src/aii_config/audit.py). Read the committed Git mode before reading a file. Exercise ordinary files, executable chapters, symlinks, gitlinks and uncommitted edits. Preserve the distinction between a pinned profile revision and the current checkout head.
- For [cover discovery](docs/covers.md), exercise both the image and its own description. A different page may have a separate image. Include a duplicate image key, an unquoted date title and a valid sibling manuscript in a batch audit. Keep the source check independent of the native renderer.
- For the [numbering adapter](src/aii_config/index.py), compare source order and digests with the audit. A preview cannot verify a final page or prove a theorem.

For the [conditioning comparison](docs/conditioning.md), run the two counterexamples and the pinned replay when inputs change. Keep execution separate from profile validation. Check new kernels before updating any fixed digest.

## Exercise the optional integration

`uv sync` installs the pinned [aii-publish executable](https://github.com/ActiveInferenceInstitute/aii-publish) from the dev dependency group; place Pandoc on PATH (CI installs it with apt). The index test skips when either is missing, so when changing numbering run this test and confirm that it passed rather than skipped.

```sh
uv run --frozen pytest -q -rs tests/test_profile.py::test_index_hashes_only_real_chapters
```

Use the [README examples](README.md) to compare `check` with `verify`. When updating a source digest, inspect the upstream change first and record its revision. The reader needs the exact statement and its assumptions.

## Run the full checks

Run from the checkout root with uv. Repeat with Python 3.11 and 3.15 using separate project environments. The [verification workflow](.github/workflows/verify.yml) defines the matrix.

```sh
uv lock --check
uv sync --frozen
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen mypy src
uv run --frozen pytest --cov=aii_config --cov-fail-under=75 --durations=5
uv build --wheel
```

Add a regression test for each behavior change. Keep the examples runnable offline after installation. Compare a dependency update with the locked baseline on both interpreters and retain the commands, versions and observed changes.

## Check compatibility with aii-publish

For the [batch report](README.md#check-portability-across-several-manuscripts),
run the two index tests with Pandoc and a publisher supporting diagnostics.
Inspect skipped tests. Compare v1 previews with the v2 source hashes and order,
including a work that requires a native renderer and a later passing work.
