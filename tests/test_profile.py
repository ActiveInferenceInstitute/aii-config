import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from aii_config.audit import audit, metadata, ordered
from aii_config.cli import main
from aii_config.profile import read, schema, validate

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
    import sys

    from aii_config.profile import ExternalCommandTimeout, run_command

    result = run_command(
        [sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"],
        timeout=10,
    )
    assert result.stdout.strip() == b"''"

    with pytest.raises(ExternalCommandTimeout) as error:
        run_command([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.2)
    assert "timed out after 0.2s" in str(error.value)


def test_run_command_diagnostic_is_bounded():
    import sys

    from aii_config.profile import ExternalCommandError, run_command

    with pytest.raises(ExternalCommandError) as error:
        run_command(
            [sys.executable, "-c", "import sys; sys.stderr.write('x' * 5000); sys.exit(3)"],
            timeout=10,
        )
    message = str(error.value)
    assert "exited with status 3" in message
    assert "xxx" in message
    assert len(message) < 500


def test_run_command_invalid_timeout_override(monkeypatch):
    from aii_config.profile import resolve_timeout

    monkeypatch.setenv("AII_CONFIG_SUBPROCESS_TIMEOUT", "0")
    with pytest.raises(ValueError):
        resolve_timeout()
    monkeypatch.setenv("AII_CONFIG_SUBPROCESS_TIMEOUT", "not-a-number")
    with pytest.raises(ValueError):
        resolve_timeout()


def test_index_preflight_timeout_is_reported(tmp_path, capsys, monkeypatch):
    root = tmp_path / "paper"
    root.mkdir()
    run(root, "init", "-q")
    folder = root / "docs/manuscript"
    folder.mkdir(parents=True)
    (folder / "01_model.md").write_text("$$x=1$$ {#eq:vfe}\n")
    commit(root)
    stub = tmp_path / "bin" / "aii-publish"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\nsleep 30\n", encoding="utf-8")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(stub.parent) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("AII_CONFIG_SUBPROCESS_TIMEOUT", "0.2")
    assert main(["index", str(root), "--preflight"]) == 2
    assert "timed out" in capsys.readouterr().err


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
