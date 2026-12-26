"""Inventory authored sources independently of PDF production or network access."""

import re
from collections.abc import Iterator, Mapping
from pathlib import Path

import yaml

from .profile import git, git_blob, roots_by_name


def ordered(names):
    """Recognize common template, supplement, sections and component layouts."""

    def natural(name):
        return [int(t) if t.isdecimal() else t for t in re.split(r"(\d+)", name)]

    return sorted(
        (
            name
            for name in names
            if re.fullmatch(
                r"docs/manuscript/(?:(?:sections/)?(?:S?\d+)[^/]*|components/(?:main_text|supplemental_sections)/[^/]+)\.md",
                name,
            )
            and not name.endswith(("/00_front_matter.md", "/00_preamble.md"))
        ),
        key=natural,
    )


def _nonblank(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _cover_blocks(config: Mapping, paper: Mapping) -> Iterator[tuple[str, object]]:
    """Prefer named covers. A later illustration can never fill in missing cover text."""
    for section in ("book", "paper"):
        parent = config.get(section)
        if isinstance(parent, dict):
            yield f"{section}.cover", parent.get("cover")
    yield "cover", config.get("cover")

    for name, pages in (
        ("paper.frontmatter", paper.get("frontmatter")),
        ("front_matter", config.get("front_matter")),
        ("frontmatter", config.get("frontmatter")),
    ):
        if isinstance(pages, list) and pages and isinstance(pages[0], dict):
            first = pages[0]
            if all(first.get(key, "cover") == "cover" for key in ("role", "kind", "type")):
                yield f"{name}[0]", first


class _ManuscriptLoader(yaml.SafeLoader):
    """Check explicit field names before YAML flattens merges and loses duplicates."""

    def compose_mapping_node(self, anchor):
        node = super().compose_mapping_node(anchor)
        fields = set()
        for key, _ in node.value:
            if isinstance(key, yaml.ScalarNode):
                field = (key.tag, key.value)
                if field in fields:
                    raise ValueError("repeated manuscript field")
                fields.add(field)
        return node


def metadata(raw: bytes | None):
    """Read declaration evidence only. Leave generated images to the native renderer."""
    if not raw:
        return {"status": "absent"}
    try:
        config = yaml.load(raw, Loader=_ManuscriptLoader)
    except (yaml.YAMLError, TypeError, ValueError, RecursionError, OverflowError):
        return {"status": "needs-adapter"}
    if not isinstance(config, dict) or not isinstance(paper := config.get("paper", {}), dict):
        return {"status": "needs-adapter"}

    title_block = paper if "paper" in config else config
    # An unquoted date, for example, becomes a datetime.date and would
    # prevent the entire audit from being serialized as JSON.
    for key in ("title", "subtitle"):
        if title_block.get(key) is not None and not isinstance(title_block[key], str):
            return {"status": "needs-adapter"}
    source = None
    has_alt = False
    for path, cover in _cover_blocks(config, paper):
        if cover is None:
            continue
        if not isinstance(cover, dict):
            return {"status": "needs-adapter"}
        if _nonblank(cover.get("image")):
            source = path
            has_alt = _nonblank(cover.get("alt"))
            break
    return {
        "status": "read",
        "title": title_block.get("title"),
        "subtitle": title_block.get("subtitle"),
        "cover": source is not None,
        "cover_alt": has_alt,
        "cover_source": source,
    }


def audit(roots: list[Path]):
    rows = []
    for name, root in sorted(roots_by_name(roots).items()):
        commit = git(root, "rev-parse", "HEAD").decode().strip()
        names = []
        excluded = []
        # Symlinks are blobs too. Their bytes contain a path, not manuscript content.
        entries = git(root, "ls-tree", "-rz", commit, "--", "docs/manuscript", "manuscript")
        for entry in entries.split(b"\0"):
            if not entry:
                continue
            header, raw_path = entry.split(b"\t", 1)
            mode, kind, _ = header.split()
            path = raw_path.decode()
            if kind == b"blob" and mode in {b"100644", b"100755"}:
                names.append(path)
            else:
                excluded.append({"path": path, "mode": mode.decode("ascii")})
        sources = ordered(names)
        configs = [
            p
            for p in names
            if p
            in {
                "docs/manuscript/config.yaml",
                "docs/manuscript/config.yml",
                "docs/manuscript/config.json",
            }
        ]
        if len(configs) > 1:
            meta = {"status": "needs-adapter"}
        else:
            meta = metadata(git_blob(root, commit + ":" + configs[0]) if configs else None)
        rows.append(
            {
                "repository": name,
                "commit": commit,
                "metadata": meta,
                "sources": sources,
                "excluded_entries": excluded,
                "disposition": "review-order"
                if sources
                else (
                    "retained-pdf"
                    if any(p.endswith(".pdf") for p in names)
                    else "no-recognized-sources"
                ),
            }
        )
    return {"schema": "aii-config/audit-v1", "repositories": rows}
