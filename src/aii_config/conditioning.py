"""Compare named finite observation laws at a common, ordered prior."""

import json
from fractions import Fraction
from hashlib import sha256

KEY = "aii.conditioning/v1"


def probability(value: str) -> Fraction:
    p = Fraction(value)
    if not 0 <= p <= 1 or str(p) != value:
        raise ValueError(f"expected a reduced probability, got {value!r}")
    return p


def compare(record: dict, revisions: dict) -> dict:
    """Recompute the normalizer and the posterior on positive prior support.

    A single row describes the chosen observation, not a complete sensor.
    Verifying a complete matrix or the identity of the producer needs replay.
    """
    prior = [probability(x) for x in record["prior"]]
    if len(prior) != len(record["states"]) or min(prior) <= 0 or sum(prior) != 1:
        raise ValueError("expected normalized positive prior support in state order")
    results: dict[str, dict] = {}
    for case in record["cases"]:
        name = case["id"]
        if name in results:
            raise ValueError(f"duplicate case {name}")
        likelihood = [probability(x) for x in case["likelihood"]]
        if len(likelihood) != len(prior):
            raise ValueError(f"{name}: likelihood axis does not match state support")
        joint = [p * a for p, a in zip(prior, likelihood, strict=True)]
        z = sum(joint, Fraction())
        if not z:
            raise ValueError(f"{name}: impossible observation")
        if str(z) != case["evidence"]:
            raise ValueError(f"{name}: wrong evidence")
        posterior = [str(j / z) for j in joint]
        if posterior != case["posterior"]:
            raise ValueError(f"{name}: wrong posterior or state order")
        results[name] = {
            "joint": list(map(str, joint)),
            "evidence": str(z),
            "posterior": posterior,
        }
    baseline = next(iter(results))
    first = results[baseline]
    for result in results.values():
        ratio = Fraction(result["evidence"]) / Fraction(first["evidence"])
        result["evidence_ratio"] = str(ratio)
        result["same_evidence"] = ratio == 1
        result["same_posterior"] = result["posterior"] == first["posterior"]
    encoded = json.dumps(
        [KEY, revisions, record], separators=(",", ":"), sort_keys=True, ensure_ascii=False
    ).encode()
    return {
        "record_sha256": sha256(encoded).hexdigest(),
        "work": record["work"],
        "id": record["id"],
        "states": record["states"],
        "cue": record["cue"],
        "baseline": baseline,
        "cases": results,
        "scope": "exact first observation on declared support",
        "producer_execution": "not checked",
    }
