"""Validate an edition independently of any one renderer or Git hosting service."""

import json
import os
import re
import signal
import subprocess
import tempfile
from dataclasses import dataclass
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


SUBPROCESS_TIMEOUT_ENV = "AII_CONFIG_SUBPROCESS_TIMEOUT"
DEFAULT_SUBPROCESS_TIMEOUT = 60.0
MAX_DIAGNOSTIC_BYTES = 400


class ExternalCommandError(ValueError):
    """A bounded external command failed or could not be started."""


class ExternalCommandTimeout(ExternalCommandError):
    """A bounded external command exceeded its configured timeout."""


@dataclass
class CommandResult:
    returncode: int
    stdout: bytes
    stderr: str


def resolve_timeout(timeout: float | None = None) -> float:
    """Resolve an explicit or environment-configured positive timeout."""
    if timeout is None:
        raw = os.environ.get(SUBPROCESS_TIMEOUT_ENV)
        if raw is None or not raw.strip():
            return DEFAULT_SUBPROCESS_TIMEOUT
        try:
            timeout = float(raw)
        except ValueError as exc:
            raise ValueError(f"{SUBPROCESS_TIMEOUT_ENV} must be a positive number") from exc
    if timeout <= 0:
        raise ValueError("subprocess timeout must be positive")
    return float(timeout)


def _terminate(process: subprocess.Popen) -> None:
    """Terminate the child (and its process group on POSIX) and reap it."""
    if process.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
    except (ProcessLookupError, OSError):
        pass
    try:
        process.wait(timeout=2)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except (ProcessLookupError, OSError):
        pass
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass


def _tail(file, limit: int = MAX_DIAGNOSTIC_BYTES) -> str:
    file.seek(0)
    data = file.read(limit + 1)[:limit]
    text = data.decode(errors="replace").strip()
    return text


def run_command(
    command: list[str],
    *,
    cwd: Path | str | None = None,
    timeout: float | None = None,
    check: bool = True,
) -> CommandResult:
    """Run an external command with closed stdin, bounded stderr and timeout."""
    duration = resolve_timeout(timeout)
    with tempfile.TemporaryFile() as error_file:
        try:
            process = subprocess.Popen(
                command,
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=error_file,
                start_new_session=os.name == "posix",
            )
        except OSError as exc:
            raise ExternalCommandError(f"failed to start {command[0]}: {exc}") from exc
        try:
            stdout, _ = process.communicate(timeout=duration)
        except subprocess.TimeoutExpired as exc:
            _terminate(process)
            try:
                process.communicate(timeout=2)
            except (subprocess.TimeoutExpired, ValueError, OSError):
                pass
            diagnostic = _tail(error_file)
            message = f"{command[0]} timed out after {duration:g}s"
            if diagnostic:
                message = f"{message}: {diagnostic}"
            raise ExternalCommandTimeout(message) from exc
        diagnostic = _tail(error_file)
    if check and process.returncode:
        message = f"{command[0]} exited with status {process.returncode}"
        if diagnostic:
            message = f"{message}: {diagnostic}"
        raise ExternalCommandError(message)
    return CommandResult(int(process.returncode or 0), stdout or b"", diagnostic)


def git(root, *args, timeout: float | None = None):
    """Read pinned Git data with closed stdin and a bounded timeout."""
    result = run_command(["git", "-C", str(root), *args], timeout=timeout, check=True)
    return result.stdout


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
