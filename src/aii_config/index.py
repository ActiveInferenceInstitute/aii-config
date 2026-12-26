"""Use aii-publish to number a committed working edition without running TeX."""

import hashlib
import shutil
import tempfile
from pathlib import Path

from .audit import audit
from .profile import (
    MAX_COMMAND_OUTPUT_BYTES,
    ExternalCommandOutputError,
    git_blob,
    read,
    roots_by_name,
    run_command,
)


def preflight(renderer, texts, base, sources, require_labels):
    """Ask the same installed writer about the complete work and map staging names back."""
    problem = {"status": "processing-error"}
    flags = ["--require-labels"] if require_labels else []
    try:
        result = run_command(
            [renderer, "--check", "--diagnostics", *flags, *texts],
            cwd=base,
            check=False,
        )
    except ExternalCommandOutputError:
        return problem
    try:
        record = read(result.stdout)
    except ValueError:
        return problem
    if not isinstance(record, dict) or record.get("schema") != "aii-publish/preflight-v1":
        return problem
    status = record.get("status")
    if status not in ("pass", "native-adapter", "missing-label", "unresolved-reference"):
        return problem
    if result.returncode != int(status != "pass"):
        return problem
    if status == "native-adapter":
        source = record.get("source")
        kind = record.get("kind")
        if source not in texts or not isinstance(kind, str) or not kind:
            return problem
        return {"status": status, "source": sources[texts.index(source)], "kind": kind}
    return {"status": status}


def index(roots: list[Path], *, check=False, require_labels=False):
    check = check or require_labels
    renderer = shutil.which("aii-publish")
    if not renderer:
        raise ValueError("install aii-publish and Pandoc before indexing")
    records = audit(roots)
    folders = roots_by_name(roots)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for row in records["repositories"]:
            if not row["sources"]:
                if check:
                    row.update(preflight={"status": "no-sources"}, sha256={})
                continue
            root = folders[row["repository"]]
            texts = []
            hashes = {}
            for i, src in enumerate(row["sources"]):
                blob = git_blob(root, row["commit"] + ":" + src)
                hashes[src] = hashlib.sha256(blob).hexdigest()
                path = base / f"{i}.md"
                path.write_bytes(blob)
                texts.append(path.name)
            if check:
                row["sha256"] = hashes
                row["preflight"] = preflight(renderer, texts, base, row["sources"], require_labels)
            with tempfile.TemporaryDirectory(dir=tmp) as current:
                out = Path(current)
                try:
                    result = run_command(
                        [
                            renderer,
                            *texts,
                            "-o",
                            str(out / "doc.json"),
                            "--index",
                            str(out / "index.json"),
                        ],
                        cwd=base,
                        check=False,
                    )
                    if result.returncode:
                        raise ExternalCommandOutputError(
                            result.stderr or f"aii-publish exited with status {result.returncode}"
                        )
                    with (out / "index.json").open("rb") as handle:
                        data = handle.read(MAX_COMMAND_OUTPUT_BYTES + 1)
                    if len(data) > MAX_COMMAND_OUTPUT_BYTES:
                        raise ExternalCommandOutputError(
                            f"index output exceeded {MAX_COMMAND_OUTPUT_BYTES} bytes"
                        )
                except ExternalCommandOutputError as error:
                    if check:
                        row["preview_error"] = True
                        continue
                    raise ValueError(f"{root.name} failed to index: {error}") from error
                row["index"] = read(data)
                if "sha256" not in row:
                    row["sha256"] = hashes
    records["schema"] = "aii-config/index-v2" if check else "aii-config/index-v1"
    if check:
        records["require_labels"] = require_labels
    return records
