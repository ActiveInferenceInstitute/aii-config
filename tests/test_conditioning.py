from pathlib import Path

import pytest
from jsonschema import ValidationError

from aii_config.conditioning import compare
from aii_config.profile import read, validate

KEY = "aii.conditioning/v1"


@pytest.fixture
def pilot():
    return read((Path(__file__).parents[1] / "examples/homeward.json").read_bytes())


def test_reject_inconsistent_claim():
    doc = read((Path(__file__).parents[1] / "examples/energies.json").read_bytes())
    doc["extensions"] = {KEY: {"prior": ["1"], "cases": []}}
    with pytest.raises(ValidationError):
        validate(doc)


def test_same_posterior_different_evidence(pilot):
    pilot["extensions"]["lab.extra/v1"] = {"observations": 1}
    result = validate(pilot)
    assert result["verified_blobs"] == 0
    assert result["uninterpreted_extensions"] == ["lab.extra/v1"]
    check = result["conditioning"]
    assert check["producer_execution"] == "not checked"
    assert check["cases"]["reference"]["joint"] == ["27/64", "3/128"]
    assert check["cases"]["weak"] == {
        "joint": ["9/64", "1/128"],
        "evidence": "19/128",
        "posterior": ["18/19", "1/19"],
        "evidence_ratio": "1/3",
        "same_evidence": False,
        "same_posterior": True,
    }


def test_same_evidence_different_posterior(pilot):
    # Counterfactual support at sea and cell 17. A tie in evidence can hide a ranking reversal.
    rec = pilot["extensions"][KEY]
    rec["states"][1] = "88281cadb3fffff"
    rec["prior"] = ["1/25", "24/25"]
    a, b = rec["cases"]
    a.update(likelihood=["9/16", "1/64"], evidence="3/80", posterior=["3/5", "2/5"])
    b.update(evidence="3/80", posterior=["1/5", "4/5"])
    weak = validate(pilot)["conditioning"]["cases"]["weak"]
    assert weak["same_evidence"] and not weak["same_posterior"]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("axes", ["state", "observation"]),
        ("states", ["sea", "sea"]),
        ("cue", ""),
        ("work", "nonexistent"),
        ("prior", ["0", "1"]),
        ("prior", ["1/3", "1/3"]),
        ("prior", ["1"]),
        ("prior", ["3/4", 0.25]),
        ("term", "term-expected-free-energy"),
    ],
)
def test_invalid_scope(pilot, key, value):
    pilot["extensions"][KEY][key] = value
    with pytest.raises((ValidationError, ValueError)):
        validate(pilot)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("likelihood", ["0", "0"]),
        ("likelihood", ["3/16"]),
        ("likelihood", ["3/16", "2/64"]),
        ("likelihood", ["2/1", "1/32"]),
        ("likelihood", ["3/0", "1/32"]),
        ("likelihood", ["1/32", "3/16"]),
        ("evidence", "57/128"),
        ("posterior", ["1/19", "18/19"]),
        ("id", "reference"),
    ],
)
def test_invalid_case(pilot, key, value):
    pilot["extensions"][KEY]["cases"][1][key] = value
    with pytest.raises((ValidationError, ValueError)):
        validate(pilot)


def test_source_identity(pilot):
    report = validate(pilot)["conditioning"]
    pilot["revisions"]["GEO_INFER"] = "b" * 40
    assert report["record_sha256"] != validate(pilot)["conditioning"]["record_sha256"]
    del pilot["revisions"]["GEO_INFER"]
    with pytest.raises(ValueError, match="missing revision"):
        validate(pilot)


def test_compare_rejects_negative_likelihood_without_schema(pilot):
    record = pilot["extensions"][KEY]
    record["cases"][1].update(likelihood=["-1/4", "1"], evidence="1/16", posterior=["-3", "4"])
    with pytest.raises(ValueError, match="expected a reduced probability"):
        compare(record, pilot["revisions"])
    with pytest.raises(ValidationError):
        validate(pilot)


def test_zero_likelihood_on_one_state(pilot):
    rec = pilot["extensions"][KEY]
    rec["cases"][1].update(likelihood=["0", "1"], evidence="1/4", posterior=["0", "1"])
    assert validate(pilot)["conditioning"]["cases"]["weak"]["joint"] == ["0", "1/4"]
    del pilot["ontology"]
    with pytest.raises(ValueError, match="unpublished"):
        validate(pilot)
