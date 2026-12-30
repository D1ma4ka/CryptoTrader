from dataclasses import fields, replace
from datetime import timedelta
from fractions import Fraction

import pytest

from signallab.events import LOCK_END, LOCK_START, Snapshot
from signallab.features import Features, extract
from signallab.fixture import PAIRS
from signallab.protocol import Window, load_protocol, windows
from signallab.replay import snapshots
from signallab.split_demo import HOUR, demo, encode, sample
from signallab.splits import split
from signallab.targets import known_examples

CONFIG, DIGEST = load_protocol()
FOLDS = windows(CONFIG)
FIT = FOLDS[0].fit_at
BARS, TICKS = sample(CONFIG)
A, B = PAIRS
US = timedelta(microseconds=1)


def features(bars=BARS, ticks=TICKS):
    return tuple(f for s in snapshots(bars, ticks, PAIRS) if (f := extract(s, CONFIG)))


ROWS = features()


def row(hour, pair=A):
    return next(f for f in ROWS if f.key == (FIT + hour * HOUR + CONFIG.offset, pair))


def test_calendar_inner_history_and_trial_limit():
    assert len(DIGEST) == 64
    assert [w.fit_at.month for w in FOLDS] == list(range(1, 7))
    assert FOLDS[-1].end == LOCK_START
    assert all(w.train_start == CONFIG.history_start for w in FOLDS)
    assert all(a.end == b.fit_at for a, b in zip(FOLDS, FOLDS[1:]))
    for w in FOLDS:
        inner = windows(CONFIG, w)
        assert len(inner) == 3 and inner[-1].end == w.fit_at
        assert all(i.train_start == w.train_start and i.end <= w.fit_at for i in inner)
    assert len(CONFIG.trials(range(12))) == 12
    with pytest.raises(ValueError, match="бюджет"):
        CONFIG.trials(range(13))
    assert CONFIG.primary_metric == "mean_daily_net_return_delta_news_minus_price"


@pytest.mark.parametrize("changes", [
    {"horizon_hours": 0}, {"label_delay_ms": -1}, {"offset_seconds": 3600},
    {"historical_news": True}, {"max_trials_per_fold": False}, {"end_exclusive": LOCK_END},
])
def test_invalid_config(changes):
    with pytest.raises((ValueError, PermissionError)):
        replace(CONFIG, **changes)


def test_features_are_only_from_known_prices():
    f = row(-6)
    assert f.return_1h == Fraction(1, 93)
    assert f.ready_at == FIT - 6 * HOUR + timedelta(seconds=2.5)
    assert f.ready_at < f.decision_at
    assert {field.name for field in fields(f)} == {"decision_at", "previous", "current", "ready_at"}
    snap = Snapshot(f.decision_at, A, (f.previous, f.current), ())
    tied = replace(f.current, first_seen_at=f.decision_at - timedelta(seconds=1.5))
    assert extract(replace(snap, candles=(f.previous, tied)), CONFIG) is None
    with pytest.raises(ValueError):
        extract(replace(snap, candles=(f.previous, row(-5).current)), CONFIG)
    assert extract(replace(snap, candles=(row(-8).current, f.current)), CONFIG) is None
    with pytest.raises(ValueError):
        extract(replace(snap, decision_at=f.decision_at + US), CONFIG)
    with pytest.raises(TypeError):
        list(snapshots([f], TICKS, PAIRS))


def test_target_readiness_and_late_correction():
    f = row(-6)
    first_ready = FIT - 2 * HOUR + timedelta(seconds=3)
    assert not known_examples([f], BARS, first_ready, CONFIG)
    original, = known_examples([f], BARS, first_ready + US, CONFIG)
    assert original.target.end_at == FIT - 2 * HOUR
    assert original.target.ready_at == first_ready
    assert original.target.return_value == Fraction(98 - 94, 94)
    corrected_at = FIT + timedelta(seconds=2)
    assert known_examples([f], BARS, corrected_at, CONFIG) == (original,)
    changed, = known_examples([f], reversed(BARS), corrected_at + US, CONFIG)
    assert changed.target.candle.version == 2
    assert changed.target.ready_at == corrected_at
    assert changed.target.return_value == Fraction(103 - 94, 94)
    assert original.features == changed.features
    delayed_base = replace(f.current, close=777, version=3, first_seen_at=FIT)
    assert known_examples([f], (*BARS, delayed_base), FIT + HOUR, CONFIG) == (changed,)


def test_multi_asset_blocks_and_purging():
    first = split(reversed(ROWS), reversed(BARS), FOLDS[0], CONFIG)
    assert len(first.train) == 6 and first.purged == 7 and first.unavailable == 2
    assert [e.features for e in first.train] == [
        row(h, pair) for h in (-8, -7, -6) for pair in PAIRS
    ]
    # У A результат готов, но B того же такта задержан. Откладывается весь блок.
    assert len(known_examples([row(-5, A), row(-5, B)], BARS, FIT, CONFIG)) == 1
    assert all(e.features != row(-4) for e in first.train)  # ровно на границе
    assert all(e.target.end_at < e.target.ready_at < FIT for e in first.train)
    assert all(type(f) is Features and FIT <= f.decision_at < FOLDS[0].end
               for f in first.validation)
    assert row(0, A) in first.validation and row(0, B) in first.validation
    second = split(ROWS, BARS, FOLDS[1], CONFIG)
    assert {row(-5, A), row(-5, B)} <= {e.features for e in second.train}
    assert next(e for e in second.train if e.features == row(-6)).target.candle.version == 2
    assert split(ROWS, (), FOLDS[0], CONFIG).validation == first.validation
    assert not split(ROWS, (), FOLDS[0], CONFIG).train


@pytest.mark.parametrize("window", [FOLDS[0], FOLDS[1], FOLDS[4], FOLDS[5]])
def test_prefix_across_fit_boundaries(window):
    cutoff = window.fit_at
    past = tuple(b for b in BARS if b.available_at < cutoff)
    future = tuple(b for b in BARS if b.available_at >= cutoff)
    ticks = [t for t in TICKS if t <= cutoff]
    expected = features(past, ticks)
    baseline = split(expected, past, window, CONFIG)
    extra = replace(past[0], version=5, close=1234, first_seen_at=cutoff)
    for variant in (BARS, past + tuple(replace(b, close=b.close + 500) for b in future),
                    past + (extra,), BARS + (extra,)):
        assert features(variant, ticks) == expected
        result = split(features(variant), variant, window, CONFIG)
        assert result.train == baseline.train
        assert (result.purged, result.unavailable) == (baseline.purged, baseline.unavailable)


def test_negative_control_latest_revision_leaks():
    # Ошибочная выборка всей истории до очистки подставила правку, недоступную в январе.
    def assert_same_version(selector):
        past = [b for b in BARS if b.available_at < FIT]
        assert selector(BARS) == selector(past), "Утечка версии цели"

    def broken(records):
        return max(b.version for b in records if b.pair == A and b.closed_at == FIT - 2 * HOUR)

    def actual(records):
        example, = known_examples([row(-6)], records, FIT, CONFIG)
        return example.target.candle.version

    assert_same_version(actual)
    with pytest.raises(AssertionError, match="Утечка версии цели"):
        assert_same_version(broken)


def test_forbidden_windows_and_invalid_rows():
    with pytest.raises(PermissionError):
        Window(CONFIG.history_start, FIT, LOCK_END)
    with pytest.raises(PermissionError):
        known_examples(ROWS, BARS, LOCK_END, CONFIG)
    with pytest.raises(ValueError, match="Повтор"):
        split((*ROWS, ROWS[0]), BARS, FOLDS[0], CONFIG)
    with pytest.raises(ValueError, match="происхождение"):
        split([replace(row(-6), ready_at=FIT)], BARS, FOLDS[0], CONFIG)
    with pytest.raises(ValueError, match="Дублирующаяся"):
        known_examples(ROWS, (*BARS, BARS[0]), FIT, CONFIG)
    with pytest.raises(ValueError, match="смешивать"):
        list(snapshots([BARS[0], replace(BARS[2], minutes=1)], TICKS, PAIRS))


def test_demo_offline_repeatability():
    report = demo()
    assert encode(report) == encode(demo())
    assert report["config_sha256"] == DIGEST
    assert [f["train"] for f in report["folds"]] == [6, 27, 48, 69, 90, 111]


def test_last_hours_before_lock_never_request_future_outcome():
    hour = LOCK_START - CONFIG.horizon
    previous, current = [
        replace(bar, event_at=t, first_seen_at=t + HOUR)
        for bar, t in zip((BARS[0], BARS[2]), (hour - 2 * HOUR, hour - HOUR))
    ]
    snap = Snapshot(hour + CONFIG.offset, A, (previous, current), ())
    f = extract(snap, CONFIG)
    assert f is not None
    assert split([f], (), FOLDS[-1], CONFIG).validation == (f,)
    assert not known_examples([f], BARS, LOCK_START, CONFIG)


def test_late_price_revision_is_visible_only_after_delivery_and_processing():
    f = row(-6)
    corrected = replace(f.current, version=2, close=110, first_seen_at=f.decision_at)
    before, after = snapshots((f.previous, f.current, corrected, row(-5).current),
                              (f.decision_at, row(-5).decision_at), (A,))
    assert extract(before, CONFIG) == f
    assert extract(after, CONFIG).return_1h == Fraction(95 - 110, 110)
    assert extract(before, CONFIG).current.version == 1
