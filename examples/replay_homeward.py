"""Explicit replay of two reviewed kernels against the pinned GNN export."""

import json
import math
import runpy
import subprocess
import sys
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from aii_config.conditioning import KEY
from aii_config.profile import git, read, validate

# Execution permission is specific to these two reviewed files. An edition
# can carry arbitrary metadata and must never choose the program to run.
PYTHON = "873ce8b8fcb08dc09de236862cf21df740f3f80e09c1f0eb75ff5eca55fac893"
JS = "c60618bf5ac017c5194395e2e4b7f8e7a27b5ed2a01fb8fd77cbcc8e9906ff49"
MODEL = "8217ca5703bf7198748d490e1e18e5f9db12a9626d500d82913172d1b5885a13"
CALL = """
const [agent, cue] = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(cueInference(agent, agent.D, cue)));
"""


def ratio(d):
    return Fraction(d["numerator"], d["denominator"])


def replay(roots):
    doc = read(Path(__file__).with_name("homeward.json").read_bytes())
    report = validate(doc, roots)
    rec = doc["extensions"][KEY]
    folders = {p.name: p for p in roots}

    def blob(source, digest):
        repo = source["repository"]
        data = git(folders[repo], "cat-file", "blob", doc["revisions"][repo] + ":" + source["path"])
        if sha256(data).hexdigest() != digest:
            raise ValueError("unreviewed replay input")
        return data

    py, js = rec["producers"]
    model = read(blob(rec["model"], MODEL))
    reference = model["matrices"]
    ids = model["space"]["state_ids"]
    support = [i for i, d in enumerate(reference["D"]) if d]
    if (
        rec["cue"] != "marine|faint"
        or [ids[i] for i in support] != rec["states"]
        or [str(Fraction(reference["D"][i])) for i in support] != rec["prior"]
        or [x["id"] for x in rec["cases"]] != ["reference", "weak"]
        or [py["entry"], js["entry"]] != ["first_update", "cueInference"]
    ):
        raise ValueError("unexpected cue, model order, entry point or prior")
    a = reference["A"]
    weak = [
        [sum(col) * p for col in zip(*a[i : i + 3], strict=True)]
        for i in range(0, len(a), 3)
        for p in (0.5, 0.25, 0.25)
    ]
    checks = {}
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / "worksheet.py"
        script.write_bytes(blob(py["source"], PYTHON))
        update = runpy.run_path(str(script))["first_update"]
        script_js = Path(tmp) / "sensor.cjs"
        script_js.write_bytes(blob(js["source"], JS) + CALL.encode())
        for case in rec["cases"]:
            agent = reference if case["id"] == "reference" else dict(reference, A=weak)
            actual = subprocess.check_output(
                ["node", str(script_js)], input=json.dumps([agent, 1]).encode(), cwd=tmp
            )
            frame = json.loads(actual, parse_float=Decimal)
            step = {
                "observation": 1,
                "prior": frame["prior"],
                "posterior": frame["posterior"],
                "free_energy": frame["freeEnergy"],
            }
            exact = update(agent, reference, ids, step)
            z = ratio(exact["agent_evidence"])
            rows = exact["agent_by_h3"]
            if (
                str(z) != case["evidence"]
                or list(rows) != rec["states"]
                or [str(ratio(rows[k]["likelihood"])) for k in rows] != case["likelihood"]
                or [str(ratio(rows[k]["posterior"])) for k in rows] != case["posterior"]
                or not math.isclose(float(frame["evidence"]), float(z), rel_tol=0, abs_tol=1e-12)
                or ratio(exact["process_cue_given_start"]) != Fraction(9, 16)
            ):
                raise ValueError(f"producer discrepancy in {case['id']}")
            checks[case["id"]] = {
                "worksheet": exact,
                "dashboard": json.loads(actual),
                "native_input_sha256": sha256(
                    json.dumps(agent, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest(),
            }
    return {
        "scope": "Two first-cue calculations. Other dashboard outputs are retained without verification.",
        "record_sha256": report["conditioning"]["record_sha256"],
        "revisions": doc["revisions"],
        "verified_blobs": report["verified_blobs"],
        "python": sys.version.split()[0],
        "node": subprocess.check_output(["node", "-v"], text=True).strip(),
        "checks": checks,
    }


if __name__ == "__main__":
    print(json.dumps(replay([Path(p) for p in sys.argv[1:]]), sort_keys=True, indent=2))
