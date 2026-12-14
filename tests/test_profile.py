import json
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


def commit(folder):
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


def test_committed_snapshot(paper, tmp_path):
    root, data, st = paper
    result = validate(data, [root])
    assert result["verified_blobs"] == 4
    assert result["traces"][0]["bridge"] == "resolved"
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
