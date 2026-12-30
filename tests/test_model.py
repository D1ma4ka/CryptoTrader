from dataclasses import replace
import pytest
from signallab.baselines import fixture
from signallab.model import ALPHAS, experiment, fit, forecast
from signallab.protocol import load_protocol, windows
from signallab.splits import split

P, _ = load_protocol()
BARS, ROWS = fixture(P)


def test_oos_trials_and_signals():
    report = experiment()
    assert len(report["folds"]) == 6
    for fold, w in zip(report["folds"], windows(P)):
        assert fold["last_ready"] < w.fit_at
        assert len(fold["attempts"]) == len(ALPHAS) * P.inner_months
        assert all(t["end"] <= w.fit_at for t in fold["attempts"])
        for p in fold["predictions"]:
            assert w.fit_at <= p["at"] < w.end and len(p["snapshot"]) == 64
            assert p["enter"] == (p["predicted"] > p["threshold"])
    assert {p["enter"] for f in report["folds"] for p in f["predictions"]} == {True, False}


@pytest.mark.parametrize("i", [0, 2, 5])
def test_refit_prefix(i):
    w = windows(P)[i]
    cut = w.fit_at.replace(day=2)
    past = [b for b in BARS if b.available_at <= cut]
    known = [r for r in ROWS if r.decision_at <= cut]
    prefix = forecast(known, past, P, w)
    modified = [replace(b, close=9999) if b.available_at > cut else b for b in BARS]
    for bars in (modified, BARS):
        result = forecast(ROWS, bars, P, w)
        result["predictions"] = [p for p in result["predictions"] if p["at"] <= cut]
        assert result == prefix
    train = split(ROWS, BARS, w, P).train
    with pytest.raises(ValueError):
        fit(train, train[-1].target.ready_at, 1)
