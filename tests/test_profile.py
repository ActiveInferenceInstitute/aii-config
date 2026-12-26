import json
import os
import subprocess
import sys
import threading
import time
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from jsonschema import Draft202012Validator, ValidationError

from aii_config import profile
from aii_config.audit import audit, metadata, ordered
from aii_config.cli import main
from aii_config.profile import (
    ExternalCommandError,
    ExternalCommandOutputError,
    ExternalCommandTimeout,
    git,
    read,
    resolve_timeout,
    run_command,
    schema,
    validate,
)

example = Path(__file__).parents[1] / "examples/energies.json"


def run(folder, *args):
    return subprocess.check_output(["git", "-C", str(folder), *args]).decode().strip()


def commit(folder, *, staged=False):
    if not staged:
        run(folder, "add", ".")
    run(
        folder,
        "-c",
        "user.name=Example",
        "-c",
        "user.email=example@example.org",
        "-c",
        "commit.gpgSign=false",
        "commit",
        "-qm",
        "sample",
    )
    return run(folder, "rev-parse", "HEAD")


@pytest.fixture()
def paper(tmp_path):
    root = tmp_path / "paper"
    root.mkdir()
    run(root, "init", "-q")

    def source(name, data):
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(data)
        return {
            "repository": "paper",
            "path": name,
            "sha256": sha256(path.read_bytes()).hexdigest(),
        }

    src = source("docs/manuscript/02_law.md", "$$x=1$$ {#eq:vfe}")
    src2 = source("proof.lean", "theorem sample (x : Nat) : x = x := rfl")
    ontology = source(
        "terms.json", '{"graph":{"nodes":[{"id":"term-energy","status":"published"}]}}'
    )
    bridge = source("bridge.json", '{"declared":{"Free":{"id":"term-energy","status":"resolved"}}}')
    statement = {
        "id": "eq:vfe",
        "term": "term-energy",
        "gnn": "Free",
        "assumptions": "finite",
        "proof": {"source": src2, "scope": "identity", "theorem": "sample"},
    }
    work = {
        "id": "w",
        "title": "Case",
        "authors": [{"name": "Writer", "affiliation": "Lab"}],
        "sections": [{"source": src, "title": "Law", "statements": [statement]}],
    }
    profile = {
        "schema": "aii-config/v1",
        "layout": {"side_mm": 10, "theme": "mono"},
        "works": [work],
        "revisions": {"paper": commit(root)},
        "ontology": ontology,
        "bridge": bridge,
    }
    return root, profile, statement


def test_schema_and_examples(capsys):
    Draft202012Validator.check_schema(schema())
    assert main(["schema"]) == 0
    assert json.loads(capsys.readouterr().out) == schema()
    assert main(["check", str(example)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["verified_blobs"] == 0
    assert len({x["term"] for x in data["traces"]}) == 3
    traces = {row["statement"]: row for row in data["traces"]}
    assert traces["eq:efe"]["identity"]["role"] == "policy-score"
    assert traces["eq:gfe_future"]["identity"]["role"] == "generalized-future-contribution"
    assert traces["eq:vfe"]["source_anchor"] == "unchecked"
    assert data["trace_comparisons"] == [
        {
            "term": "term-variational-free-energy",
            "left": {"work": "fep", "statement": "eq:eq_VFE_functional"},
            "right": {"work": "gnn", "statement": "eq:vfe"},
            "status": "assumptions-mismatch",
            "differences": ["conditioning", "role", "support"],
            "mathematical_equivalence": "unassessed",
        }
    ]


@pytest.mark.parametrize(
    ("label", "field", "value"),
    [
        ("eq:efe", "role", "fixed-observation"),
        ("eq:efe", "conditioning", ["observation"]),
        ("eq:efe", "preference", "not-applicable"),
        ("eq:vfe", "conditioning", ["observation", "policy"]),
        ("eq:vfe", "horizon", "three steps"),
        ("eq:gfe_future", "horizon", None),
        ("eq:gfe_future", "role", "generalized-objective"),
    ],
)
def test_energy_identity_rejects_conflicting_declarations(label, field, value):
    data = read(example.read_bytes())
    statements = data["works"][1]["sections"][0]["statements"]
    identity = next(st["identity"] for st in statements if st["id"] == label)
    if value is None:
        del identity[field]
    else:
        identity[field] = value
    with pytest.raises(ValidationError):
        Draft202012Validator(schema()).validate(data)
    with pytest.raises(ValidationError):
        validate(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("conditioning", ["observation", "policy\n"]),
        ("support", ["positive-outcome-preferences\n"]),
    ],
)
def test_energy_identity_rejects_trailing_newlines(field, value, tmp_path, capsys):
    data = read(example.read_bytes())
    statements = data["works"][1]["sections"][0]["statements"]
    identity = next(st["identity"] for st in statements if st["id"] == "eq:vfe")
    identity[field] = value
    with pytest.raises(ValidationError) as error:
        Draft202012Validator(schema()).validate(data)
    assert error.value.validator == "pattern"
    assert list(error.value.path)[-3:-1] == ["identity", field]

    profile = tmp_path / "energies.json"
    profile.write_text(json.dumps(data))
    assert main(["check", str(profile)]) == 2
    assert f".identity.{field}[" in capsys.readouterr().err


def test_pinned_anchors_and_comparison_are_independent(paper):
    root, data, st = paper
    section = data["works"][0]["sections"][0]
    anchor_path = root / section["source"]["path"]
    anchor_path.write_text("$$x=1$$ {#eq:vfe}\n$$x=2$$ {#eq:alternative}\n")
    section["source"]["sha256"] = sha256(anchor_path.read_bytes()).hexdigest()
    data["revisions"]["paper"] = commit(root)
    st["identity"] = {
        "role": "policy-score",
        "conditioning": ["policy", "observation"],
        "horizon": "one step",
        "preference": "outcome-preference-law",
        "support": ["positive-outcome-preferences"],
    }
    other = {
        **st,
        "id": "eq:alternative",
        "identity": {**st["identity"], "conditioning": ["observation", "policy"]},
    }
    section["statements"].append(other)

    result = validate(data, [root])
    assert [row["source_anchor"] for row in result["traces"]] == ["verified", "verified"]
    (comparison,) = result["trace_comparisons"]
    assert comparison["status"] == "declared-assumptions-match"
    assert comparison["differences"] == []
    assert comparison["mathematical_equivalence"] == "unassessed"

    other["identity"]["horizon"] = "two steps"
    (comparison,) = validate(data)["trace_comparisons"]
    assert comparison["status"] == "assumptions-mismatch"
    assert comparison["differences"] == ["horizon"]

    del other["identity"]
    (comparison,) = validate(data)["trace_comparisons"]
    assert comparison["status"] == "unassessed"
    assert comparison["differences"] is None


def test_committed_snapshot(paper, tmp_path):
    root, data, st = paper
    result = validate(data, [root])
    assert result["verified_blobs"] == 4
    assert result["traces"][0]["bridge"] == "resolved"
    assert result["traces"][0]["identity"] == {"status": "unassessed"}
    (root / "proof.lean").write_text("changed")
    assert validate(data, [root]) == result
    head = commit(root)
    assert validate(data, [root])["different_checkout_heads"] == {"paper": head}
    st["gnn"] = "Other"
    assert validate(data, [root])["traces"][0]["bridge"] == "unresolved"
    file = tmp_path / "test.json"
    file.write_text(json.dumps(data))
    assert main(["verify", str(file), str(root)]) == 0
    assert main(["audit", str(root)]) == 0
    assert audit([root])["repositories"][0]["sources"] == ["docs/manuscript/02_law.md"]


@pytest.mark.parametrize(
    "mode",
    [
        "term",
        "author",
        "duplicate",
        "anchor",
        "digest",
        "proof",
        "bridge",
        "no-pin",
        "no-checkout",
        "no-terms",
        "no-bridge",
    ],
)
def test_invalid(paper, mode):
    root, data, st = paper
    w = data["works"][0]
    if mode == "term":
        st["term"] = "term-other"
    if mode == "author":
        w["authors"][0]["name"] = "Active Inference Institute"
    if mode == "duplicate":
        w["sections"].append(dict(w["sections"][0], title="Repeated"))
    if mode == "anchor":
        st["id"] = "eq:other"
    if mode == "digest":
        data["bridge"]["sha256"] = "1" * 64
    if mode == "proof":
        st["proof"]["theorem"] = "other"
    if mode == "no-pin":
        data["bridge"]["repository"] = "extra"
    if mode == "no-terms":
        del data["ontology"]
    if mode == "no-bridge":
        del data["bridge"]
    if mode == "bridge":
        path = root / "bridge.json"
        path.write_text(path.read_text().replace("term-energy", "term-other"))
        data["bridge"]["sha256"] = sha256(path.read_bytes()).hexdigest()
        data["revisions"]["paper"] = commit(root)
    with pytest.raises(ValueError):
        validate(data, [] if mode == "no-checkout" else [root])


@pytest.mark.parametrize("bad", ["/tmp/name", "../relative", "a/../b", "a/./b", "a//b", "-no/.."])
def test_path(bad):
    data = read(example.read_bytes())
    data["bridge"]["path"] = bad
    with pytest.raises(ValidationError):
        validate(data)


def test_invalid_input(tmp_path):
    for data in ['{"key":"a","key":"b"}', '{"x":NaN}']:
        with pytest.raises(ValueError):
            read(data)
    f = tmp_path / "malformed.json"
    f.write_text("{}")
    assert main(["check", str(f)]) == 2
    assert main(["verify", str(example), str(tmp_path)]) == 2


def test_deeply_nested_profile_is_a_reader_error(tmp_path, capsys):
    profile = tmp_path / "deep.json"
    profile.write_text("[" * 100_000 + "]" * 100_000)
    assert main(["check", str(profile)]) == 2
    assert capsys.readouterr().err.startswith("aii-config: ")


def test_multiple_manuscript_configs_are_ambiguous(paper, capsys):
    root, _, _ = paper
    folder = root / "docs/manuscript"
    (folder / "config.yaml").write_text("paper: {title: YAML}\n")
    (folder / "config.json").write_text('{"paper": {"title": "JSON"}}\n')
    revision = commit(root)
    assert main(["audit", str(root)]) == 0
    row = json.loads(capsys.readouterr().out)["repositories"][0]
    assert row["commit"] == revision
    assert row["metadata"] == {"status": "needs-adapter"}
    assert row["sources"] == ["docs/manuscript/02_law.md"]


def test_bounded_runner_rejects_oversized_output():
    for stream in ("stdout", "stderr"):
        command = [sys.executable, "-c", f"import sys; sys.{stream}.write('x' * 8192)"]
        with pytest.raises(ExternalCommandOutputError, match="output exceeded"):
            run_command(command, timeout=5.0, max_output_bytes=1024)


@pytest.mark.parametrize(
    ("mode", "timeout", "max_output_bytes"),
    [("timeout", 2.0, None), ("overflow", 10.0, 1024), ("exited", 2.0, None)],
)
def test_bounded_runner_kills_descendants(tmp_path, mode, timeout, max_output_bytes):
    pidfile = tmp_path / "descendant.pid"
    script = (
        "import subprocess, sys, time; from pathlib import Path; "
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        f"Path({str(pidfile)!r}).write_text(str(child.pid)); "
        + ("sys.stdout.write('x' * 8192); sys.stdout.flush(); " if mode == "overflow" else "")
        + ("time.sleep(60)" if mode != "exited" else "")
    )
    error = ExternalCommandOutputError if mode == "overflow" else ExternalCommandTimeout
    with pytest.raises(error):
        run_command(
            [sys.executable, "-c", script],
            timeout=timeout,
            max_output_bytes=max_output_bytes,
        )
    pid = int(pidfile.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        state = subprocess.run(
            ["ps", "-p", str(pid), "-o", "stat="], capture_output=True, text=True, check=False
        ).stdout.strip()
        if not state or state.startswith("Z"):
            break
        time.sleep(0.05)
    else:
        pytest.fail(f"descendant process {pid} survived {mode}")


def test_large_git_blob_verifies_and_indexes(paper, tmp_path, monkeypatch):
    from aii_config.index import index

    root, data, _ = paper
    section = data["works"][0]["sections"][0]
    chapter = root / section["source"]["path"]
    chapter.write_text("$$x=1$$ {#eq:vfe}\n" + "x" * (16 * 1024 * 1024))
    data["revisions"]["paper"] = commit(root)
    section["source"]["sha256"] = sha256(chapter.read_bytes()).hexdigest()
    assert validate(data, [root])["verified_blobs"] == 4

    stub = tmp_path / "bin" / "aii-publish"
    stub.parent.mkdir()
    stub.write_text(
        "#!/bin/sh\n"
        "out= index=\n"
        "while [ $# -gt 0 ]; do\n"
        '  case "$1" in\n'
        "    -o) out=$2; shift 2 ;;\n"
        "    --index) index=$2; shift 2 ;;\n"
        "    *) shift ;;\n"
        "  esac\n"
        "done\n"
        'printf \'%s\\n\' \'{"schema":"aii-publish/document-v1"}\' > "$out"\n'
        'printf \'%s\\n\' \'{"schema":"aii-publish/index-v1","formalisms":[]}\' > "$index"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(stub.parent) + os.pathsep + os.environ["PATH"])

    row = index([root])["repositories"][0]
    assert row["sha256"] == {section["source"]["path"]: section["source"]["sha256"]}
    assert row["index"]["schema"] == "aii-publish/index-v1"


def test_git_output_is_bounded(tmp_path, monkeypatch):
    stub = tmp_path / "bin" / "git"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\nprintf '%08192d' 0\n", encoding="utf-8")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(stub.parent) + os.pathsep + os.environ["PATH"])
    monkeypatch.setattr(profile, "MAX_COMMAND_OUTPUT_BYTES", 1024)
    with pytest.raises(ValueError, match="output exceeded"):
        git(tmp_path)


def install_renderer_stub(tmp_path, monkeypatch, *, preflight=None, preview=None):
    monkeypatch.setenv("RENDERER_CALLS", str(tmp_path / "renderer-calls"))
    stub = tmp_path / "bin" / "aii-publish"
    stub.parent.mkdir()
    preflight = (
        preflight or """printf '%s\\n' '{"schema":"aii-publish/preflight-v1","status":"pass"}'"""
    )
    preview = (
        preview
        or """printf '%s\\n' '{"schema":"aii-publish/index-v1","formalisms":[]}' > "$index" """
    )
    stub.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        "  *--check*)\n"
        '    echo preflight >> "$RENDERER_CALLS"\n'
        f"    {preflight}\n"
        "    exit 0 ;;\n"
        "esac\n"
        "out= index=\n"
        "while [ $# -gt 0 ]; do\n"
        '  case "$1" in\n'
        "    -o) out=$2; shift 2 ;;\n"
        "    --index) index=$2; shift 2 ;;\n"
        "    *) shift ;;\n"
        "  esac\n"
        "done\n"
        'printf \'%s\\n\' \'{"schema":"aii-publish/document-v1"}\' > "$out"\n'
        'echo preview >> "$RENDERER_CALLS"\n'
        f"{preview}\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(stub.parent) + os.pathsep + os.environ["PATH"])


@pytest.mark.parametrize("phase", ["preflight", "preview"])
def test_index_oversized_renderer_output_is_a_finding(paper, tmp_path, monkeypatch, phase):
    from aii_config.index import index

    root, _, _ = paper
    # Both outputs are valid JSON without the byte cap.
    if phase == "preflight":
        command = """printf '%8192s' '{"schema":"aii-publish/preflight-v1","status":"pass"}'"""
    else:
        command = (
            """printf '%8192s' '{"schema":"aii-publish/index-v1","formalisms":[]}' > "$index" """
        )
    install_renderer_stub(tmp_path, monkeypatch, **{phase: command})
    monkeypatch.setattr(profile, "MAX_COMMAND_OUTPUT_BYTES", 1024)
    monkeypatch.setattr("aii_config.index.MAX_COMMAND_OUTPUT_BYTES", 1024)
    row = index([root], check=True)["repositories"][0]
    if phase == "preflight":
        assert row["preflight"] == {"status": "processing-error"}
        assert row["index"]["schema"] == "aii-publish/index-v1"
    else:
        assert row["preflight"] == {"status": "pass"}
        assert row["preview_error"] is True
        assert "index" not in row


def test_source_order():
    base = "docs/manuscript/"
    paths = [base + n + ".md" for n in ("11_results", "2_design", "S02_added")]
    assert ordered(paths + [base + "README.md", base + "00_preamble.md"]) == [
        paths[1],
        paths[0],
        paths[2],
    ]
    assert metadata(b"[]")["status"] == "needs-adapter"
    assert metadata(b"front_matter: [{image: a, alt: b}]")["cover_alt"]


def test_discovery_checks_committed_mode_before_reading_sources_or_config(paper):
    root, _, _ = paper
    folder = root / "docs/manuscript"
    alias = folder / "00_abstract.md"
    alias.symlink_to("0A_abstract.md")
    (folder / "0A_abstract.md").write_text("# Abstract\n")
    (folder / "config.yaml").symlink_to("metadata.yaml")
    (folder / "config.yml").write_text("title: Regular config\n")
    commit(root)
    # A worktree replacement must not change classification of the committed alias.
    alias.unlink()
    alias.write_text("Uncommitted replacement")
    result = audit([root])["repositories"][0]
    assert result["sources"] == ["docs/manuscript/0A_abstract.md", "docs/manuscript/02_law.md"]
    assert result["metadata"]["title"] == "Regular config"
    assert result["excluded_entries"] == [
        {"path": "docs/manuscript/00_abstract.md", "mode": "120000"},
        {"path": "docs/manuscript/config.yaml", "mode": "120000"},
    ]


def test_alias_only_edition_does_not_supply_a_pdf_or_metadata(paper):
    root, _, _ = paper
    folder = root / "docs/manuscript"
    (folder / "02_law.md").unlink()
    (folder / "config.yaml").symlink_to("absent.yml")
    (folder / "work.pdf").symlink_to("absent.pdf")
    commit(root)
    result = audit([root])["repositories"][0]
    assert result["metadata"]["status"] == "absent"
    assert result["disposition"] == "no-recognized-sources"
    assert len(result["excluded_entries"]) == 2


def test_book_cover_comes_from_committed_config(paper, capsys):
    root, _, _ = paper
    config = root / "docs/manuscript/config.yaml"
    content = example.with_name("book-cover.yaml").read_bytes()
    config.write_bytes(content)
    revision = commit(root)
    config.write_text("paper: {title: Local draft}\n")
    assert main(["audit", str(root)]) == 0
    row = json.loads(capsys.readouterr().out)["repositories"][0]
    assert row["commit"] == revision
    assert row["metadata"]["cover"] is True and row["metadata"]["cover_alt"] is True
    assert row["metadata"]["title"] == "Inference with two reports"
    assert row["metadata"]["cover_source"] == "book.cover"


def test_index_hashes_only_real_chapters(paper):
    import shutil

    from aii_config.index import index

    if not shutil.which("aii-publish") or not shutil.which("pandoc"):
        pytest.skip("optional aii-publish and Pandoc integration")
    root, _, _ = paper
    (root / "docs/manuscript/00_alias.md").symlink_to("02_law.md")
    (root / "docs/manuscript/config.yaml").write_text("book: {cover: {image: book.png}}")
    commit(root)
    row = index([root])["repositories"][0]
    assert row["metadata"] == audit([root])["repositories"][0]["metadata"]
    assert row["metadata"]["cover_source"] == "book.cover"
    assert list(row["sha256"]) == ["docs/manuscript/02_law.md"]
    assert row["index"]["formalisms"] == [{"kind": "equation", "label": "eq:vfe", "number": 1}]


def test_index_preflight_runs_with_a_stub_renderer(paper, tmp_path, monkeypatch, capsys):
    """The index/preflight path is exercised without an installed aii-publish."""
    root, _, _ = paper
    stub = tmp_path / "bin" / "aii-publish"
    stub.parent.mkdir()
    stub.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        "  *--check*)\n"
        '    printf \'%s\\n\' \'{"schema":"aii-publish/preflight-v1","status":"pass"}\'\n'
        "    exit 0 ;;\n"
        "esac\n"
        "out= index=\n"
        "while [ $# -gt 0 ]; do\n"
        '  case "$1" in\n'
        "    -o) out=$2; shift 2 ;;\n"
        "    --index) index=$2; shift 2 ;;\n"
        "    *) shift ;;\n"
        "  esac\n"
        "done\n"
        'printf \'%s\\n\' \'{"schema":"aii-publish/document-v1"}\' > "$out"\n'
        'printf \'%s\\n\' \'{"schema":"aii-publish/index-v1","formalisms":'
        '[{"kind":"equation","label":"eq:vfe","number":1}]}\' > "$index"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(stub.parent) + os.pathsep + os.environ["PATH"])

    assert main(["index", str(root), "--preflight", "--require-labels"]) == 0
    row = json.loads(capsys.readouterr().out)["repositories"][0]
    assert row["preflight"] == {"status": "pass"}
    assert list(row["sha256"]) == ["docs/manuscript/02_law.md"]
    assert row["index"]["formalisms"] == [{"kind": "equation", "label": "eq:vfe", "number": 1}]


def test_gitlink_is_excluded_and_executable_chapter_retained(paper):
    root, profile, _ = paper
    revision = profile["revisions"]["paper"]
    run(root, "update-index", "--chmod=+x", "docs/manuscript/02_law.md")
    run(
        root,
        "update-index",
        "--add",
        "--cacheinfo",
        "160000",
        revision,
        "docs/manuscript/03_sub.md",
    )
    commit(root, staged=True)
    row = audit([root])["repositories"][0]
    assert row["sources"] == ["docs/manuscript/02_law.md"]
    assert row["excluded_entries"] == [{"path": "docs/manuscript/03_sub.md", "mode": "160000"}]


@pytest.mark.parametrize(
    "raw",
    [
        "paper: {title: 2026-12-15}",
        "paper: {cover: {image: old.png, alt: Old, image: new.png}}",
    ],
)
def test_ambiguous_metadata_is_local_to_a_committed_manuscript(paper, tmp_path, capsys, raw):
    root, _, _ = paper
    config = root / "docs/manuscript/config.yaml"
    config.write_text(raw)
    revision = commit(root)
    config.write_text("paper: {title: Uncommitted correction}")
    other = tmp_path / "sibling"
    other.mkdir()
    run(other, "init", "-q")
    target = other / "docs/manuscript/config.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"paper":{"title":"2026-12-15","cover":{"image":"paper.png","alt":"A"}}}')
    sibling_commit = commit(other)
    assert main(["audit", str(root), str(other)]) == 0
    a, b = json.loads(capsys.readouterr().out)["repositories"]
    assert a["commit"] == revision
    assert a["metadata"] == {"status": "needs-adapter"}
    assert a["sources"] == ["docs/manuscript/02_law.md"]
    assert b["commit"] == sibling_commit
    assert b["metadata"]["title"] == "2026-12-15"
    assert b["metadata"]["cover_alt"] is True


def test_portable_review_keeps_a_complete_batch(tmp_path, capsys):
    import shutil

    if not shutil.which("aii-publish") or not shutil.which("pandoc"):
        pytest.skip("optional publication integration")
    if b"--diagnostics" not in subprocess.check_output(["aii-publish", "--help"]):
        pytest.skip("requires aii-publish with machine-readable preflight")
    works = [
        ("plain", "$$x$$ {#eq:x}", "pass"),
        ("native", r"\begin{definition}A\end{definition}", "native-adapter"),
        ("labelled", r"\begin{definition}[D]\label{def:d}A\end{definition}", "native-adapter"),
        ("unresolved", r"See \eqref{eq:absent}.", "unresolved-reference"),
        ("missing", "$$x$$", "missing-label"),
        ("empty", "", "no-sources"),
    ]
    roots = []
    for name, body, _ in works:
        root = tmp_path / name
        root.mkdir()
        run(root, "init", "-q")
        (root / "README.md").write_text("Guide")
        if body:
            folder = root / "docs/manuscript"
            folder.mkdir(parents=True)
            chapter = folder / "01_model.md"
            chapter.write_text(body + "\n")
        commit(root)
        if body:
            chapter.write_text("uncommitted change")
        roots.append(str(root))
    assert main(["index", "--preflight", "--require-labels", *roots]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["schema"] == "aii-config/index-v2"
    rows = {row["repository"]: row for row in report["repositories"]}
    for name, body, status in works:
        record = rows[name]
        assert record["preflight"]["status"] == status
        if body:
            assert record["sha256"] == {
                "docs/manuscript/01_model.md": sha256((body + "\n").encode()).hexdigest()
            }
        if status == "native-adapter":
            assert record["preflight"]["source"] == "docs/manuscript/01_model.md"
            assert record["preflight"]["kind"] == "definition"
            assert "index" in record
    assert main(["index", "--preflight", roots[4]]) == 0
    assert json.loads(capsys.readouterr().out)["repositories"][0]["preflight"]["status"] == "pass"


def test_run_command_closes_stdin_and_bounds_timeout():
    result = run_command(
        [sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"],
        timeout=10,
    )
    assert result.stdout.strip() == b"''"

    with pytest.raises(ExternalCommandTimeout) as error:
        run_command([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.2)
    assert "timed out after 0.2s" in str(error.value)


def test_run_command_shares_cleanup_deadline(monkeypatch):
    popen = subprocess.Popen
    elapsed = 0.0
    children = []

    def slow_reap(*args, **kwargs):
        child = popen(*args, **kwargs)
        children.append(child)
        wait = child.wait

        def reap(timeout=None):
            nonlocal elapsed
            returncode = wait(timeout=timeout)
            elapsed += 0.75
            return returncode

        monkeypatch.setattr(child, "wait", reap)
        return child

    def slow_reader(*, target, args, daemon):
        thread = threading.Thread(target=target, args=args, daemon=daemon)
        join = thread.join

        def delayed_join(timeout):
            nonlocal elapsed
            # Model a reader using all the remaining time without a wall-clock assertion.
            elapsed += timeout
            join(timeout=timeout)

        monkeypatch.setattr(thread, "join", delayed_join)
        return thread

    monkeypatch.setattr(profile, "time", SimpleNamespace(monotonic=lambda: elapsed))
    monkeypatch.setattr(
        profile, "threading", SimpleNamespace(Event=threading.Event, Thread=slow_reader)
    )
    monkeypatch.setattr(profile.subprocess, "Popen", slow_reap)
    with pytest.raises(ExternalCommandTimeout):
        run_command([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.05)
    assert children[0].returncode is not None
    assert elapsed <= 1.0


@pytest.mark.parametrize("read_in_flight", [False, True], ids=["not-started", "in-flight"])
def test_run_command_closes_held_stderr_on_timeout(monkeypatch, read_in_flight):
    popen = subprocess.Popen
    read_fd, write_fd = os.pipe()
    with (
        os.fdopen(read_fd, "rb", buffering=0) as reader,
        os.fdopen(write_fd, "wb", buffering=0) as writer,
    ):

        def hold_stderr(*args, **kwargs):
            # Keep a second writer open beyond the subprocess lifetime.
            kwargs["stderr"] = writer
            child = popen(*args, **kwargs)
            child.stderr = reader
            return child

        cancelled = threading.Event()
        started = threading.Event()
        reads = []
        if read_in_flight:
            read_stderr = reader.read

            def finish_read_after_cancellation(size):
                chunk = read_stderr(size)
                if chunk:
                    reads.append(chunk)
                    started.set()
                    cancelled.wait(timeout=5)
                return chunk

            class WaitingQueue(profile.SimpleQueue):
                def get(self, *args, **kwargs):
                    # Only allow the collector to time out once the read is in flight.
                    assert started.wait(timeout=5)
                    return super().get(*args, **kwargs)

            monkeypatch.setattr(profile, "SimpleQueue", WaitingQueue)
            monkeypatch.setattr(reader, "read", finish_read_after_cancellation)

        def delayed_reader(*, target, args, daemon):
            def read():
                # Simulate a stderr reader that wasn't scheduled until cancellation.
                if args[0] is reader and not read_in_flight:
                    cancelled.wait(timeout=5)
                target(*args)

            return threading.Thread(target=read, daemon=daemon)

        diagnostic = b"held stderr\n"
        writer.write(diagnostic + b"x" * 800)
        monkeypatch.setattr(
            profile, "threading", SimpleNamespace(Event=lambda: cancelled, Thread=delayed_reader)
        )
        monkeypatch.setattr(profile.subprocess, "Popen", hold_stderr)
        with pytest.raises(ExternalCommandTimeout, match=": held stderr$"):
            run_command(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                timeout=0.5,
                max_output_bytes=len(diagnostic),
            )
        if read_in_flight:
            assert reads == [diagnostic + b"x"]
        assert reader.closed


def test_run_command_diagnostic_is_bounded():
    with pytest.raises(ExternalCommandError) as error:
        run_command(
            [sys.executable, "-c", "import sys; sys.stderr.write('x' * 5000); sys.exit(3)"],
            timeout=10,
        )
    message = str(error.value)
    assert "exited with status 3" in message
    assert "xxx" in message
    assert len(message) < 500


@pytest.mark.parametrize("value", ["0", "not-a-number", "nan", "inf"])
def test_run_command_invalid_timeout_override(monkeypatch, value):
    monkeypatch.setenv("AII_CONFIG_SUBPROCESS_TIMEOUT", value)
    with pytest.raises(ValueError, match="finite and positive"):
        resolve_timeout()


@pytest.mark.parametrize("failure", [OSError("broken pipe reader"), MemoryError()])
def test_run_command_reaps_child_after_drain_error(monkeypatch, failure):
    popen = subprocess.Popen
    children = []

    def fail_read(_size):
        raise failure

    def broken_pipe(*args, **kwargs):
        child = popen(*args, **kwargs)
        children.append(child)
        monkeypatch.setattr(child.stdout, "read", fail_read)
        return child

    monkeypatch.setattr(profile.subprocess, "Popen", broken_pipe)
    detail = str(failure) or type(failure).__name__
    with pytest.raises(ExternalCommandError, match=f"failed to drain .* output: {detail}") as exc:
        run_command(
            [sys.executable, "-c", "import time; print('ready', flush=True); time.sleep(30)"],
            timeout=2,
        )
    assert exc.value.__cause__ is failure
    assert not isinstance(exc.value, ExternalCommandOutputError)
    assert children[0].returncode is not None


@pytest.mark.parametrize("phase", ["preflight", "preview"])
def test_renderer_read_error_aborts_batch(paper, tmp_path, capsys, monkeypatch, phase):
    root, _, _ = paper
    install_renderer_stub(tmp_path, monkeypatch)
    popen = subprocess.Popen

    def fail_read(_size):
        raise OSError("renderer pipe unavailable")

    def broken_pipe(command, **kwargs):
        child = popen(command, **kwargs)
        if Path(command[0]).name == "aii-publish" and ("--check" in command) == (
            phase == "preflight"
        ):
            monkeypatch.setattr(child.stdout, "read", fail_read)
        return child

    monkeypatch.setattr(profile.subprocess, "Popen", broken_pipe)
    assert main(["index", str(root), "--preflight"]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "failed to drain aii-publish output: renderer pipe unavailable" in captured.err


@pytest.mark.parametrize("phase", ["preflight", "preview"])
def test_index_timeout_is_reported(tmp_path, capsys, monkeypatch, phase):
    root = tmp_path / "paper"
    root.mkdir()
    run(root, "init", "-q")
    folder = root / "docs/manuscript"
    folder.mkdir(parents=True)
    (folder / "01_model.md").write_text("$$x=1$$ {#eq:vfe}\n")
    commit(root)
    calls = tmp_path / "renderer-calls"
    stall = f"printf '%s\\n' 'renderer stalled during {phase}' >&2; sleep 30"
    install_renderer_stub(tmp_path, monkeypatch, **{phase: stall})
    # Allow the new shell script to start and emit its diagnostic before
    # timing out. The stub stalls for 30 s. The runner tests separately
    # exercise the 0.2 s deadline without assuming the child has started.
    monkeypatch.setenv("AII_CONFIG_SUBPROCESS_TIMEOUT", "2")
    assert main(["index", str(root), "--preflight"]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    expected = ["preflight"] if phase == "preflight" else ["preflight", "preview"]
    assert calls.read_text().splitlines() == expected
    assert f"aii-publish timed out after 2s: renderer stalled during {phase}" in captured.err


def test_git_timeout_maps_to_cli_error_code(paper, tmp_path, capsys, monkeypatch):
    root, _, _ = paper
    stub = tmp_path / "bin" / "git"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\nsleep 30\n", encoding="utf-8")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(stub.parent) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("AII_CONFIG_SUBPROCESS_TIMEOUT", "0.2")
    assert main(["audit", str(root)]) == 2
    assert "timed out" in capsys.readouterr().err
