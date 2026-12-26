"""Validate an edition independently of any one renderer or Git hosting service."""

import json
import math
import os
import re
import selectors
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from importlib.resources import files
from itertools import combinations
from pathlib import Path
from queue import Empty, SimpleQueue
from typing import BinaryIO

from jsonschema import Draft202012Validator

from .conditioning import KEY, compare

MAX_COMMAND_OUTPUT_BYTES = 16 * 1024 * 1024
GIT_BLOB_MAX_OUTPUT_BYTES = 256 * 1024 * 1024
SUBPROCESS_TIMEOUT_ENV = "AII_CONFIG_SUBPROCESS_TIMEOUT"
DEFAULT_SUBPROCESS_TIMEOUT = 60.0
MAX_DIAGNOSTIC_BYTES = 400
_DRAIN_POLL_SECONDS = 0.05

if sys.platform == "win32":
    import _winapi
    import msvcrt

    def _windows_pipe_available(fd: int) -> int | None:
        # Windows did not support os.set_blocking() on pipes until Python 3.12.
        try:
            return _winapi.PeekNamedPipe(msvcrt.get_osfhandle(fd))[0]
        except OSError as exc:
            if exc.winerror == _winapi.ERROR_BROKEN_PIPE:
                return None
            raise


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


class ExternalCommandError(ValueError):
    """A bounded external command failed or could not be started."""


class ExternalCommandTimeout(ExternalCommandError):
    """A bounded external command exceeded its configured timeout."""


class ExternalCommandOutputError(ExternalCommandError):
    """An external command's output could not be captured within its limit."""


@dataclass
class CommandResult:
    returncode: int
    stdout: bytes
    stderr: str


def resolve_timeout(timeout: float | None = None) -> float:
    """Resolve an explicit or environment-configured finite, positive timeout."""
    if timeout is None:
        raw = os.environ.get(SUBPROCESS_TIMEOUT_ENV)
        if raw is None or not raw.strip():
            return DEFAULT_SUBPROCESS_TIMEOUT
        try:
            timeout = float(raw)
        except ValueError as exc:
            raise ValueError(f"{SUBPROCESS_TIMEOUT_ENV} must be finite and positive") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("subprocess timeout must be finite and positive")
    return float(timeout)


def _kill_process_group(process: subprocess.Popen) -> None:
    """Stop the child even if only its descendants still hold the pipes open."""
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
            return
        except OSError:
            pass
    process.kill()


def run_command(
    command: Sequence[str],
    *,
    cwd: Path | str | None = None,
    timeout: float | None = None,
    check: bool = True,
    max_output_bytes: int | None = None,
) -> CommandResult:
    """Run with closed stdin, a deadline and a hard byte limit on each output stream."""
    duration = resolve_timeout(timeout)
    limit = MAX_COMMAND_OUTPUT_BYTES if max_output_bytes is None else max_output_bytes
    if limit <= 0:
        raise ValueError("max_output_bytes must be positive")

    # Installation paths can be much longer than the retained stderr excerpt.
    program = Path(command[0]).name[:64]
    deadline = time.monotonic() + duration
    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            start_new_session=os.name == "posix",
        )
    except OSError as exc:
        raise ExternalCommandError(f"failed to start {program}: {exc.strerror}") from exc
    out, err = process.stdout, process.stderr
    assert out is not None and err is not None
    stdout, stderr = bytearray(), bytearray()
    drained: SimpleQueue[Exception | None] = SimpleQueue()
    stopped = threading.Event()

    def drain(stream: BinaryIO, buffer: bytearray, keep: int) -> None:
        size = 0
        try:
            with stream, ExitStack() as resources:
                fd = stream.fileno()
                selector: selectors.BaseSelector | None = None
                if sys.platform != "win32":
                    os.set_blocking(fd, False)
                    selector = resources.enter_context(selectors.DefaultSelector())
                    selector.register(fd, selectors.EVENT_READ)
                while True:
                    finishing = stopped.is_set()
                    if finishing:
                        # Take one nonblocking stderr read, within both remaining caps.
                        if stream is not err:
                            break
                        read_size = min(limit - size, keep - len(buffer))
                        if read_size <= 0:
                            break
                    else:
                        read_size = min(64 * 1024, limit - size + 1)
                    if sys.platform == "win32":
                        available = _windows_pipe_available(fd)
                        if available is None:
                            break
                        chunk = stream.read(min(read_size, available)) if available else None
                    else:
                        chunk = stream.read(read_size)
                    if chunk is None:
                        if finishing:
                            break
                        if selector is None:
                            stopped.wait(_DRAIN_POLL_SECONDS)
                        else:
                            selector.select(_DRAIN_POLL_SECONDS)
                        continue
                    if not chunk:
                        break
                    size += len(chunk)
                    overflow = size > limit
                    if not overflow or stream is err:
                        # An in-flight read can cross the cap after cancellation.
                        remaining = keep - len(buffer)
                        if len(chunk) <= remaining:
                            buffer.extend(chunk)
                        elif remaining > 0:
                            buffer.extend(chunk[:remaining])
                    if overflow:
                        raise ExternalCommandOutputError(f"{program} output exceeded {limit} bytes")
                    if finishing:
                        break
        except (OSError, ValueError, MemoryError) as exc:
            # Notify the collector even if growing the output buffer failed.
            drained.put(exc)
        else:
            drained.put(None)

    threads: list[threading.Thread] = []
    timeout_failure: Empty | subprocess.TimeoutExpired | None = None
    output_failure: ExternalCommandOutputError | None = None
    diagnostic_limit = min(limit, MAX_DIAGNOSTIC_BYTES)
    try:
        for stream, buffer, keep in ((out, stdout, limit), (err, stderr, diagnostic_limit)):
            thread = threading.Thread(target=drain, args=(stream, buffer, keep), daemon=True)
            thread.start()
            threads.append(thread)
        for _ in threads:
            failure = drained.get(timeout=max(0.0, deadline - time.monotonic()))
            if isinstance(failure, ExternalCommandOutputError):
                raise failure
            if failure is not None:
                raise ExternalCommandError(
                    f"failed to drain {program} output: {str(failure) or type(failure).__name__}"
                ) from failure
        returncode = process.wait(timeout=max(0.0, deadline - time.monotonic()))
    except (Empty, subprocess.TimeoutExpired) as exc:
        timeout_failure = exc
    except ExternalCommandOutputError as exc:
        output_failure = exc
    finally:
        # Killing a group is asynchronous. Even when spawn consumes the whole
        # command budget, reap and drain under one bounded shutdown deadline.
        cleanup_deadline = time.monotonic() + 1.0
        try:
            if process.returncode is None:
                _kill_process_group(process)
        finally:
            # Stop readers even if a writer outside the process group still holds a pipe.
            stopped.set()
            try:
                if process.returncode is None:
                    process.wait(timeout=max(0.0, cleanup_deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                # A pending kill must not replace the original timeout or drain error.
                pass
            finally:
                for stream in (out, err)[len(threads) :]:
                    stream.close()
                for thread in threads:
                    thread.join(timeout=max(0.0, cleanup_deadline - time.monotonic()))

    diagnostic = stderr.decode(errors="replace").strip()
    if output_failure is not None:
        if diagnostic:
            raise ExternalCommandOutputError(f"{output_failure}: {diagnostic}") from output_failure
        raise output_failure
    if timeout_failure is not None:
        message = f"{program} timed out after {duration:g}s"
        if diagnostic:
            message = f"{message}: {diagnostic}"
        raise ExternalCommandTimeout(message) from timeout_failure
    if check and returncode:
        message = f"{program} exited with status {returncode}"
        if diagnostic:
            message = f"{message}: {diagnostic}"
        raise ExternalCommandError(message)
    return CommandResult(returncode, bytes(stdout), diagnostic)


def git(root, *args, timeout: float | None = None):
    """Read Git data with a bounded deadline and output size."""
    return run_command(["git", "-C", str(root), *args], timeout=timeout).stdout


def git_blob(root, spec):
    """Read one committed Git blob; blobs may legitimately exceed the command cap."""
    return run_command(
        ["git", "-C", str(root), "cat-file", "blob", spec],
        max_output_bytes=GIT_BLOB_MAX_OUTPUT_BYTES,
    ).stdout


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
        data = git_blob(folders[name], f"{repos[name]}:{path}")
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
