import json
import sqlite3
from datetime import timedelta
from decimal import Decimal as D

import pytest

from signallab.baselines import RULES
from signallab.fixture import DAY
from signallab.paper import Journal, Tick, poll, run


def tick(t, bid, delay=0, restart=False):
    at = DAY + timedelta(seconds=t)
    return Tick(at, at + timedelta(seconds=delay), D(bid), D(bid + 1), D(100), restart)


def test_restoration_pause_and_replay(tmp_path):
    db = sqlite3.connect(tmp_path / "stream.sqlite")
    j = Journal(db, RULES)
    assert j.append(tick(0, 99))["reason"] == "прогрев"
    assert j.append(tick(2, 100))["pending"]
    assert j.append(tick(2, 100)) is None
    opened = j.append(tick(6, 100))
    assert opened["position"] > 0
    db.close()
    assert json.loads(run(tmp_path, "replay", 1))["cash"] == str(opened["cash"])
    run(tmp_path, "pause", 1)
    assert "Пауза" in run(tmp_path, "live", 1)
    run(tmp_path, "resume", 1)
    with sqlite3.connect(tmp_path / "stream.sqlite") as db:
        j = Journal(db)
        observed = j.append(tick(1000, 90, restart=True))
        assert observed["position"] == opened["position"] and not observed["pending"]
        assert j.append(tick(1002, 89))["reason"] == "sell"
        assert not j.append(tick(1006, 88))["position"]
        assert Journal(db).latest == j.latest
        db.execute("UPDATE ticks SET result='{}' WHERE rowid=1")
        with pytest.raises(ValueError, match="расходится"):
            Journal(db)


def test_drop_and_staleness():
    j = Journal(sqlite3.connect(":memory:"), RULES)
    j.append(tick(0, 100))
    j.append(tick(2, 101))
    assert not j.append(tick(6, 105, restart=True))["position"]
    assert j.append(tick(7, 99, delay=6))["reason"] == "задержка"
    assert j.append(tick(14, 109))["reason"] == "прогрев"


def test_public_units():
    raw = dict(symbol="BTCUSDT", closeTime=int(DAY.timestamp()) * 1000,
               bidPrice="100", askPrice="101", bidQty="2", askQty="1")
    assert poll(True, lambda _: json.dumps(raw), lambda: DAY).volume == 1
    raw["closeTime"] *= 1000
    with pytest.raises(ValueError):
        poll(False, lambda _: json.dumps(raw), lambda: DAY)


def test_reconnect_cancels_pending_and_rechecks_rules(tmp_path, monkeypatch):
    from signallab import paper

    checks = []
    restarts = []
    events = iter([tick(0, 100), tick(2, 101), None, tick(6, 102, restart=True)])

    def feed(restart):
        restarts.append(restart)
        event = next(events)
        if event is None:
            raise TimeoutError("offline")
        return event

    monkeypatch.setattr(paper, "instruments", lambda: checks.append(True) or RULES)
    monkeypatch.setattr(paper, "poll", feed)
    monkeypatch.setattr(paper.time, "sleep", lambda _: None)
    run(tmp_path, "live", 4)
    last = json.loads(run(tmp_path, "replay", 1))
    assert restarts == [True, False, False, True] and len(checks) == 2
    assert last["reason"] == "прогрев" and not last["pending"] and D(last["position"]) == 0
    assert "offline" in (tmp_path / "sessions.jsonl").read_text()


def test_replay_checks_primary_key():
    db = sqlite3.connect(":memory:")
    Journal(db, RULES).append(tick(0, 100))
    db.execute("UPDATE ticks SET id='other'")
    with pytest.raises(ValueError, match="ID"):
        Journal(db)
