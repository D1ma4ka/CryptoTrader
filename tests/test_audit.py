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


def test_refit_and_execution_prefix_with_future_revisions(monkeypatch):
    from signallab import ablation
    from signallab.features import extract
    from signallab.fixture import PAIRS
    from signallab.protocol import windows
    from signallab.replay import snapshots

    config, _ = load_protocol()
    bars, rows = fixture(config)
    posts = tuple(ablation.messages(rows))
    full = ablation.demo()["scenarios"]
    for index in (0, 3, 5):
        cut = windows(config)[index].fit_at + timedelta(hours=25, seconds=10)
        later = cut + timedelta(seconds=2)
        past = [b for b in bars if b.available_at <= cut]
        changed = [replace(b, close=b.close + 200) if b.available_at > cut else b for b in bars]
        changed.append(replace(past[-1], version=2, first_seen_at=later, close=777))
        edits = [replace(p, text="будущее") if p.available_at > cut else p for p in posts]
        old = next(p for p in reversed(posts) if p.available_at < cut)
        edits.append(replace(old, version=3, first_seen_at=later, text="правка"))
        for inputs, messages in ((past, [p for p in posts if p.available_at <= cut]), (changed, edits)):
            ticks = sorted({r.decision_at for r in rows if inputs is changed or r.decision_at <= cut})
            features = tuple(f for snap in snapshots(inputs, ticks, PAIRS) if (f := extract(snap, config)))
            monkeypatch.setattr(ablation, "fixture", lambda _: (inputs, features))
            monkeypatch.setattr(ablation, "messages", lambda _: messages)
            monkeypatch.setattr(ablation, "windows", lambda c: windows(c)[:index + 1])
            for name, result in ablation.demo()["scenarios"].items():
                expected = full[name]
                assert result["fits"] == expected["fits"][:index + 1]
                for left, right in ((result["predictions"], expected["predictions"]),
                                    (result["run"]["trace"], expected["run"]["trace"])):
                    assert [x for x in left if x["at"] <= cut] == [x for x in right if x["at"] <= cut]
