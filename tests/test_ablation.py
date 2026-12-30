from datetime import timedelta

from signallab.ablation import context, demo, messages, text_fit, vector
from signallab.baselines import fixture
from signallab.protocol import load_protocol


def test_edit_delay_and_missing_text():
    _, rows = fixture(load_protocol()[0])
    row = next(r for r in rows if r.decision_at.hour == 4)
    posts = tuple(messages([row]))
    assert context(row, posts, timedelta(), False)[0] == ["открытие", "канала"]
    assert context(row, posts, timedelta(seconds=2), False) == ([], [])
    later = next(r for r in rows if r.decision_at == row.decision_at + timedelta(hours=1)
                 and r.current.pair == row.current.pair)
    assert context(later, posts, timedelta(), False)[0] == ["ремонт", "канала"]
    assert context(later, posts, timedelta(), True)[0] == []
    idf, _ = text_fit([["прошлое"]], [1])
    assert vector(["будущее"], idf) == {}


def test_paired_runs():
    result = demo()
    assert result["effect"] is None and not result["historical_enabled"]
    runs = result["scenarios"]
    assert runs["price"]["run"]["trace"] == runs["removed"]["run"]["trace"]
    for scenario in runs.values():
        assert [p["snapshot"] for p in scenario["predictions"]] == [
            p["snapshot"] for p in runs["price"]["predictions"]]
        assert all(t < p["at"] for p in scenario["predictions"] for _, _, t in p["posts"])
    assert runs["text"]["predictions"] != runs["late"]["predictions"]


def test_cannot_advance_a_late_edit():
    import pytest
    _, rows = fixture(load_protocol()[0])
    row = next(r for r in rows if r.decision_at.hour == 4)
    with pytest.raises(ValueError, match="задержка"):
        context(row, messages([row]), -timedelta(minutes=1), False)
