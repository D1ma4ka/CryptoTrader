from dataclasses import replace
from decimal import Decimal as D

import pytest

from signallab.baselines import CASH, compare, fixture, simulate
from signallab.protocol import load_protocol

CONFIG, _ = load_protocol()
_, ROWS = fixture(CONFIG)
DATA = [r for r in ROWS if r.decision_at >= CONFIG.validation_start]


def test_common_clock_and_monthly_accounting():
    runs = compare()["runs"]
    assert runs["cash"]["equity"] == CASH
    for run in runs.values():
        assert len(run["monthly"]) == 6
        assert [x["at"] for x in run["trace"]] == [x["at"] for x in runs["cash"]["trace"]]
        assert sum(m["fees"] for m in run["monthly"].values()) == run["fees"]
        assert sum(m["end"] - m["start"] for m in run["monthly"].values()) == run["equity"] - CASH
    assert sum(m["trades"] for m in runs["hold"]["monthly"].values()) == 1
    assert sum(m["trades"] for m in runs["passive"]["monthly"].values()) == 2


def test_manual_round_trip():
    a, b = DATA[0], DATA[2]
    first = replace(a, previous=replace(a.previous, close=990), current=replace(a.current, close=1000))
    second = replace(b, previous=first.current, current=replace(b.current, close=900))
    result = simulate("trend", [first, second], CONFIG)
    # 2.5 lots, ask 1000.20 and 10 bps rounded up, then bid 900 minus 10 bps.
    assert result["fees"] == (D("1001.21") + D("899.10")) * D("0.0025")
    assert result["equity"] == CASH + D("2.5") * (D("899.10") - D("1001.21")) - result["fees"]
    assert result["trace"][:1] == simulate("trend", [first], CONFIG)["trace"]
    with pytest.raises(ValueError):
        simulate("hold", [ROWS[0]], CONFIG)
