"""Use aii-publish to number a committed working edition without running TeX."""

import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from .audit import audit
from .profile import git, read, roots_by_name


def index(roots: list[Path]):
    renderer = shutil.which("aii-publish")
    if not renderer:
        raise ValueError("install aii-publish and Pandoc before indexing")
    records = audit(roots)
    folders = roots_by_name(roots)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for row in records["repositories"]:
            if not row["sources"]:
                continue
            root = folders[row["repository"]]
            texts = []
            hashes = {}
            for i, src in enumerate(row["sources"]):
                blob = git(root, "cat-file", "blob", row["commit"] + ":" + src)
                hashes[src] = hashlib.sha256(blob).hexdigest()
                path = base / f"{i}.md"
                path.write_bytes(blob)
                texts.append(path.name)
            with tempfile.TemporaryDirectory(dir=tmp) as current:
                out = Path(current)
                result = subprocess.run(
                    [
                        renderer,
                        *texts,
                        "-o",
                        str(out / "doc.json"),
                        "--index",
                        str(out / "index.json"),
                    ],
                    cwd=base,
                    capture_output=True,
                    check=False,
                )
                if result.returncode:
                    raise ValueError(
                        f"{root.name} failed to index: {result.stderr.decode(errors='replace')[:400]}"
                    )
                row["index"] = read((out / "index.json").read_bytes())
                row["sha256"] = hashes
    records["schema"] = "aii-config/index-v1"
    return records
