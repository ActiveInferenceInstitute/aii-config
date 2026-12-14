"""Inventory authored sources independently of PDF production or network access."""

import re
from pathlib import Path

import yaml

from .profile import git, roots_by_name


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


def metadata(raw):
    if not raw:
        return {"status": "absent"}
    try:
        config = yaml.safe_load(raw)
        paper = config.get("paper", config)
        cover = paper.get("cover") or {}
        front = paper.get("frontmatter") or config.get("front_matter") or []
        if isinstance(front, list) and front and isinstance(front[0], dict) and not cover:
            cover = front[0]
        return {
            "status": "read",
            "title": paper.get("title"),
            "subtitle": paper.get("subtitle"),
            "cover": bool(cover.get("image")),
            "cover_alt": bool(cover.get("alt")),
        }
    except (yaml.YAMLError, AttributeError, TypeError, ValueError):
        return {"status": "needs-adapter"}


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
        meta = metadata(
            git(root, "cat-file", "blob", commit + ":" + configs[0]) if configs else None
        )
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
