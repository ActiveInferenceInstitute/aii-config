# Finding a manuscript cover in committed sources

The `audit` and `index` commands share a source reader. Use `audit` to check which declaration it found, even if the renderer and its input images are unavailable.

## Reproduce a mixed book and paper example

From the checkout root, make a small local example and audit its committed configuration. The example contains a paper title, a book cover and a separate front-matter figure.

```sh
edition=$(mktemp -d)
git -C "$edition" init -q
mkdir -p "$edition/docs/manuscript"
cp examples/book-cover.yaml "$edition/docs/manuscript/config.yaml"
git -C "$edition" add docs/manuscript/config.yaml
git -C "$edition" -c user.name=Example -c user.email=example@example.org commit -qm "Add example"
uv run --frozen aii-config audit "$edition"
```

In `repositories[0].metadata`, expect the paper title “Inference with two reports”, `cover_source` equal to `book.cover`, and both `cover` and `cover_alt` true. The [example](../examples/book-cover.yaml) has no numbered chapters, so its disposition is `no-recognized-sources`. A paper title does not determine where the cover lives.

## Read the flags

The scanner reads a regular committed `docs/manuscript/config.json`, `config.yaml` or `config.yml`. Exactly one recognized configuration must exist: two or more candidates yield `metadata.status = needs-adapter` instead of selecting one by path order. A symlink cannot supply the configuration. A working edit becomes visible only after a commit.

For status `read`, `cover_source` names the first block with a nonblank string in `image`. The lookup order is

1. `book.cover`, then `paper.cover`, following the [shared template](https://github.com/docxology/template/blob/87704feae0a4490ef7dad9c931d268e8c30273c2/infrastructure/rendering/_pdf_title_page_images.py#L26-L39).
2. A top-level `cover`.
3. The first page of `paper.frontmatter`, `front_matter` or `frontmatter`, in that order. Only the first list item is eligible. It must be an image mapping. Explicit `role`, `kind` or `type` markers must say `cover`. Untagged first images follow the convention used by the GNN companion manuscripts.

| Source | cover | cover_alt | Interpretation |
| --- | --- | --- | --- |
| Selected image with nonblank string `alt` | true | true | A description is declared for this image. |
| Selected image with no `alt`, a blank value or a non-string | true | false | Inspect the native figure registry and exported edition. |
| Only a later illustration, a file list, a generator or an orphan `alt` | false | false | No recognized image declaration. The source path is null. |

The selected block alone supplies the description. For example, deleting `book.cover.alt` from the sample and committing the edit changes `cover_alt` to false. The other figure's text remains its own. A title, caption or credit cannot substitute for `alt`.

An absent configuration gives status `absent`. Unreadable or unsupported documents give `needs-adapter`. These statuses omit both flags. Count unknown records separately when summarizing a fleet.

## Verify the edition

A template token, custom drawing or figure registry can provide an image or description outside these layouts. Inspect the native build in those cases. Check which file the renderer chose, whether it matches the data, and whether the actual HTML or tagged PDF exposes a useful description. The scanner performs no filesystem lookup of the image path and makes no accessibility decision.

## Diagnose ambiguous declarations without losing the batch

Keep each field unique within its own mapping. Consider this declaration.

```yaml
paper:
  cover:
    image: original.png
    alt: Original data series
    image: replacement.png
```

Accepting the last image would silently pair the replacement with the old
description. A repeated field in YAML or JSON now yields
`metadata.status = needs-adapter`. The scanner checks explicit keys before
expanding YAML merges. A single explicit override of a merged default remains
valid. Review the override and its inherited description together.

Quote titles and subtitles that could be parsed as dates, numbers or booleans.
For example, use `title: "2026-12-15"`. Missing and null titles remain optional.
A non-text title or subtitle on the selected title block also yields
`needs-adapter`. Multiple recognized configuration files in the same manuscript
also yield `needs-adapter`. The command still reports the commit, chapter list
and other repositories in the audit. Correct the source, commit the edit and
repeat the audit. A local edit alone cannot repair a committed declaration.
