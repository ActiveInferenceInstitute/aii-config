"""Validate an edition independently of any one renderer or Git hosting service."""

import json
import re
import subprocess
from hashlib import sha256
from importlib.resources import files
from itertools import combinations
from pathlib import Path

from jsonschema import Draft202012Validator

from .conditioning import KEY, compare


def distinct(rows):
    result = {}
    for key, value in rows:
        if key in result:
            raise ValueError(f"duplicate key {key}")
        result[key] = value
    return result


def read(data):
    def invalid(token):
        raise ValueError(f"invalid JSON constant {token}")

    return json.loads(data, object_pairs_hook=distinct, parse_constant=invalid)


def schema():
    return read(files("aii_config").joinpath("profile.schema.json").read_bytes())


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE)


def roots_by_name(roots):
    return distinct((p.name, p) for p in roots)


def _trace_identity(statement: dict) -> dict:
    identity = statement.get("identity")
    if identity is None:
        return {"status": "unassessed"}
    return {
        **identity,
        "status": "declared",
        "conditioning": sorted(identity["conditioning"]),
        "support": sorted(identity["support"]),
    }


def _compare_trace_identities(traces: list[dict]) -> list[dict]:
    by_term: dict[str, list[dict]] = {}
    for trace in traces:
        by_term.setdefault(trace["term"], []).append(trace)
    comparisons = []
    for term, peers in by_term.items():
        for left, right in combinations(peers, 2):
            a, b = left["identity"], right["identity"]
            differences: list[str] | None = None
            status = "unassessed"
            if a["status"] == b["status"] == "declared":
                differences = sorted(key for key in a.keys() | b.keys() if a.get(key) != b.get(key))
                status = "assumptions-mismatch" if differences else "declared-assumptions-match"
            comparisons.append(
                {
                    "term": term,
                    "left": {"work": left["work"], "statement": left["statement"]},
                    "right": {"work": right["work"], "statement": right["statement"]},
                    "status": status,
                    "differences": differences,
                    "mathematical_equivalence": "unassessed",
                }
            )
    return comparisons


def validate(doc, roots: list[Path] | None = None):
    """Resolve only pinned Git blobs. Never run anything supplied by a profile."""
    Draft202012Validator(schema()).validate(doc)
    repos = doc["revisions"]
    folders = roots_by_name(roots or [])
    drift = {}
    if roots is not None:
        for name, commit in repos.items():
            if name not in folders:
                raise ValueError(f"missing checkout for {name}")
            head = git(folders[name], "rev-parse", "HEAD").decode().strip()
            if git(folders[name], "cat-file", "-t", commit).strip() != b"commit":
                raise ValueError(f"expected a commit for {name}")
            if head != commit:
                drift[name] = head
    checked: dict[tuple[str, str], str] = {}

    def load(source):
        name, path = source["repository"], source["path"]
        if name not in repos:
            raise ValueError(f"missing revision for {name}")
        key = (name, path)
        if key in checked and checked[key] != source["sha256"]:
            raise ValueError(f"inconsistent file digests for {key}")
        checked[key] = source["sha256"]
        if roots is None:
            return None
        data = git(folders[name], "cat-file", "blob", f"{repos[name]}:{path}")
        if sha256(data).hexdigest() != source["sha256"]:
            raise ValueError(f"digest mismatch for {name}/{path}")
        return data

    def resource(name):
        if name in doc:
            data = load(doc[name])
            if data is not None:
                return read(data)
        return None

    ontology, bridge = resource("ontology"), resource("bridge")
    terms = (
        distinct((row["id"], row) for row in ontology["graph"]["nodes"])
        if ontology is not None
        else {}
    )
    works = distinct((w["id"], w) for w in doc["works"])
    figures = distinct((f["id"], f) for f in doc.get("figures", []))
    for f in figures.values():
        load(f["source"])
    traces = []
    for wid, work in works.items():
        for person in work["authors"]:
            if person["name"].strip().casefold() == "active inference institute":
                raise ValueError("put the Institute in affiliation")
        seen: set[str] = set()
        for section in work["sections"]:
            raw = load(section["source"])
            for st in section.get("statements", []):
                label, term = st["id"], st["term"]
                if label in seen:
                    raise ValueError(f"duplicate statement in {wid}: {label}")
                seen.add(label)
                if "ontology" not in doc:
                    raise ValueError("statements require an ontology")
                if ontology is not None and (
                    term not in terms or terms[term]["status"] != "published"
                ):
                    raise ValueError(f"unpublished or missing term {term}")
                if raw is not None:
                    md = raw.decode()
                    matches = re.findall(
                        r"(?:\{#"
                        + re.escape(label)
                        + r"(?=\s|\})|\\label\{"
                        + re.escape(label)
                        + r"\})",
                        md,
                    )
                    if len(matches) != 1:
                        raise ValueError(f"expected one source anchor for {wid}/{label}")
                state = "unmapped"
                if "gnn" in st:
                    if "bridge" not in doc:
                        raise ValueError("GNN labels require a bridge")
                    state = "unchecked"
                    if bridge is not None:
                        entry = bridge["declared"].get(st["gnn"])
                        if not entry or entry["status"] != "resolved":
                            state = "unresolved"
                        elif entry["id"] != term:
                            raise ValueError(f"GNN term mismatch for {label}")
                        else:
                            state = "resolved"
                if "proof" in st:
                    proof = st["proof"]
                    lean = load(proof["source"])
                    if lean is not None and not re.search(
                        r"(?m)^\s*theorem\s+" + re.escape(proof["theorem"]) + r"\s", lean.decode()
                    ):
                        raise ValueError(f"missing theorem for {label}")
                traces.append(
                    {
                        "work": wid,
                        "statement": label,
                        "term": term,
                        "bridge": state,
                        "assumptions": st["assumptions"],
                        "identity": _trace_identity(st),
                        "source_anchor": "verified" if raw is not None else "unchecked",
                        "proof": st.get("proof"),
                    }
                )
    extensions = doc.get("extensions", {})
    interpreted = {}
    if KEY in extensions:
        record = extensions[KEY]
        if record["work"] not in works:
            raise ValueError("unknown conditioning work")
        term = record["term"]
        if "ontology" not in doc or (
            ontology is not None and terms.get(term, {}).get("status") != "published"
        ):
            raise ValueError(f"unpublished or missing term {term}")
        load(record["model"])
        for producer in record["producers"]:
            load(producer["source"])
        interpreted["conditioning"] = compare(record, repos)
    return {
        **interpreted,
        "schema": doc["schema"],
        "revisions": repos,
        "different_checkout_heads": drift,
        "verified_blobs": len(checked) if roots is not None else 0,
        "works": list(works),
        "figures": list(figures),
        "traces": traces,
        "trace_comparisons": _compare_trace_identities(traces),
        "uninterpreted_extensions": sorted(set(extensions) - {KEY}),
    }
