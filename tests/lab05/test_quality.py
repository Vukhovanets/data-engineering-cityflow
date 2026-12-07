from __future__ import annotations

import copy
import json
import random
from pathlib import Path

from pipeline.validator import load_contract, validate_fixture_data

DATA_DIR = Path("lab05/test_data/S02")


def test_contract_structure():
    contract = load_contract()
    assert contract["contract_version"] == "cityflow_v1"
    rule_ids = [r["rule_id"] for r in contract["rules"]]
    assert rule_ids == [f"Q{i:02d}" for i in range(1, 11)]


def test_fixture_normal():
    fixture = json.loads((DATA_DIR / "normal.json").read_text(encoding="utf-8"))
    expected = json.loads((DATA_DIR / "expected.json").read_text(encoding="utf-8"))["normal"]
    result = validate_fixture_data(fixture)
    assert result["status"] in ("PASS", "WARN")
    assert result["publish"] is True
    assert result["event_counts"] == expected


def test_fixture_mixed():
    fixture = json.loads((DATA_DIR / "mixed.json").read_text(encoding="utf-8"))
    expected = json.loads((DATA_DIR / "expected.json").read_text(encoding="utf-8"))["mixed"]
    result = validate_fixture_data(fixture)
    assert result["publish"] is True
    assert result["event_counts"] == expected


def test_fixture_incomplete_blocked():
    fixture = json.loads((DATA_DIR / "incomplete.json").read_text(encoding="utf-8"))
    expected = json.loads((DATA_DIR / "expected.json").read_text(encoding="utf-8"))["incomplete"]
    result = validate_fixture_data(fixture)
    assert result["status"] == expected["batch_status"]
    assert result["publish"] is expected["publish"]


def test_fixture_mixed_order_independence():
    fixture = json.loads((DATA_DIR / "mixed.json").read_text(encoding="utf-8"))
    baseline = validate_fixture_data(fixture)

    shuffled = copy.deepcopy(fixture)
    rng = random.Random(42)
    rng.shuffle(shuffled["events"])
    rng.shuffle(shuffled["orders"])

    after_shuffle = validate_fixture_data(shuffled)
    assert after_shuffle["event_counts"] == baseline["event_counts"]
    assert after_shuffle["accepted_event_ids"] == baseline["accepted_event_ids"]
