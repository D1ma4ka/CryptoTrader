import json
import socket
from dataclasses import replace
from datetime import timedelta

import pytest

from signallab import fixture
from signallab.__main__ import main
from signallab.events import LOCK_END, LOCK_START, check_interval
from signallab.replay import clock

STEP = timedelta(microseconds=1)


def forbidden(*args, **kwargs):
    pytest.fail("Запрещённое обращение к ресурсу")


@pytest.mark.parametrize(("start", "end"), [
    (LOCK_START, LOCK_END), (LOCK_START - STEP, LOCK_START + STEP),
    (LOCK_END - STEP, LOCK_END + STEP), (LOCK_START - STEP, LOCK_END + STEP),
    (LOCK_START + STEP, LOCK_START + 2 * STEP),
])
def test_guard_before_io(monkeypatch, start, end):
    monkeypatch.setattr(fixture, "files", forbidden)
    with pytest.raises(PermissionError, match="Защищённое"):
        fixture.load_day(start, end)


def test_half_open_boundaries_and_whitelist(monkeypatch):
    monkeypatch.setattr(fixture, "files", forbidden)
    check_interval(LOCK_START - STEP, LOCK_START)
    check_interval(LOCK_END, LOCK_END + STEP)
    with pytest.raises(PermissionError, match="синтетический"):
        fixture.load_day(LOCK_END, LOCK_END + STEP)
    for start, end in ((LOCK_END, LOCK_END), (LOCK_END, LOCK_START)):
        with pytest.raises(ValueError):
            fixture.load_day(start, end)


def test_guard_in_memory():
    events, _ = fixture.load_day()
    for times in ([LOCK_START], [LOCK_END - STEP], [LOCK_START - STEP, LOCK_END]):
        with pytest.raises(PermissionError):
            list(clock(times))
    for changes in ({"event_at": LOCK_START}, {"published_at": LOCK_START},
                    {"first_seen_at": LOCK_START}, {"first_seen_at": LOCK_START - STEP}):
        with pytest.raises(PermissionError):
            replace(events[-1], **changes)


def test_bad_checksum(monkeypatch, tmp_path):
    (tmp_path / "synthetic.json").write_bytes(b"[]")
    (tmp_path / "synthetic.sha256").write_text("0" * 64)
    monkeypatch.setattr(fixture, "files", lambda name: tmp_path)
    with pytest.raises(ValueError, match="контрольная сумма"):
        fixture.load_day()


def test_offline_repeatable_trace(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    main()
    first = capsys.readouterr().out
    main()
    assert first == capsys.readouterr().out
    assert "СИНТЕТИКА" in first
    lines = (tmp_path / "runs/demo.jsonl").read_bytes().splitlines()
    assert len(lines) == 2 and lines[0] == lines[1]
    report = json.loads(lines[0])
    assert report["data_sha256"] == fixture.load_day()[1]
    assert len(report["code_sha256"]) == 64
    decisions = report["decisions"]
    assert len(decisions) == 20
    for row in decisions:
        for e in row["inputs"]:
            assert e["event_id"] and e["version"] and e["source"]
            assert e["event_at"] <= e["first_seen_at"] <= e["available_at"] < row["decision_at"]
            if "published_at" in e:
                assert e["published_at"] <= e["first_seen_at"]
                assert e["original_zone"] and e["time_origin"]
            else:
                assert e["closed_at"] <= e["first_seen_at"]
