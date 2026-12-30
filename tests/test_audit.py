from dataclasses import replace
from datetime import timedelta

import pytest

from signallab.baselines import costs, fixture, quote, simulate
from signallab.events import LOCK_END, LOCK_START
from signallab.market import parse_archive
from signallab.paper import poll
from signallab.protocol import load_protocol


def test_rolling_window_must_be_clear_before_network():
    with pytest.raises(PermissionError):
        poll(False, lambda _: pytest.fail("Запрос до проверки окна"),
             lambda: LOCK_END + timedelta(hours=12))
    with pytest.raises(PermissionError):
        parse_archive(b"invalid", "invalid", LOCK_START, LOCK_END)


def test_quote_must_not_anticipate_observation():
    config, _ = load_protocol()
    _, rows = fixture(config)
    row = rows[0]
    late = replace(row.current, first_seen_at=row.decision_at - timedelta(seconds=2))
    with pytest.raises(ValueError, match="доступна"):
        quote(replace(row, current=late), -1)


def test_cost_sensitivity_and_prefix():
    config, _ = load_protocol()
    _, rows = fixture(config)
    validation = [r for r in rows if r.decision_at >= config.validation_start]
    more = replace(config, execution=replace(config.execution, fee_bps_per_side=20))
    assert costs(more).fee == 2 * costs(config).fee
    for name in ("trend", "passive", "hold", "cash"):
        run = simulate(name, validation, config)
        shorter = simulate(name, validation[:96], config)
        assert shorter["trace"] == run["trace"][:48]
        expensive = simulate(name, validation, more)
        assert expensive["fees"] == run["fees"] * 2
        assert expensive["equity"] == run["equity"] - run["fees"]
