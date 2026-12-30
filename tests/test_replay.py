from dataclasses import FrozenInstanceError, fields, replace
from datetime import timedelta, timezone

import pytest

from signallab.events import Candle, News, Snapshot
from signallab.fixture import PAIRS, TICKS, load_day
from signallab.replay import clock, replay
from signallab.strategy import decide

EVENTS, _ = load_day()
A, B = PAIRS


def at(index, pair=A):
    return next(replay(EVENTS, [TICKS[index]], (pair,)))


def test_strategy_boundary():
    observed = []

    def spy(snapshot):
        assert type(snapshot) is Snapshot
        assert {f.name for f in fields(snapshot)} == {"decision_at", "pair", "candles", "news"}
        assert type(snapshot.candles) is type(snapshot.news) is tuple
        for e in (*snapshot.candles, *snapshot.news):
            assert type(e) in (Candle, News)
            assert e.pair == snapshot.pair
            assert e.available_at < snapshot.decision_at
            with pytest.raises(FrozenInstanceError):
                e.version = 100
        with pytest.raises(FrozenInstanceError):
            snapshot.news = ()
        observed.append(snapshot)
        return decide(snapshot)

    decisions = list(replay(EVENTS, TICKS, PAIRS, spy))
    assert observed == [d.snapshot for d in decisions]
    assert len(observed) == 20
    assert observed[2].news == ()  # более поздние такты не меняют старый снимок


def test_candle_close_delivery_and_tie():
    bar = next(e for e in EVENTS if e.event_id == "AAA-2")
    assert bar.event_at < TICKS[0] < bar.closed_at
    times = (TICKS[0], bar.closed_at, bar.first_seen_at, bar.available_at, TICKS[8])
    assert [bar in d.snapshot.candles for d in replay(EVENTS, times, (A,))] == [
        False, False, False, False, True
    ]
    assert at(7).signal.direction == "пропуск"
    assert at(8).signal.price_change == -4
    with pytest.raises(ValueError):
        replace(bar, first_seen_at=bar.event_at)


def test_delayed_news_and_revision():
    assert at(1).snapshot.news == ()
    assert at(2).signal.news_tone == 1
    assert at(5).snapshot.news[0].version == 1
    assert at(5).signal.direction == "рост"
    assert [e.version for e in at(6).snapshot.news] == [2]
    assert at(6).signal.direction == "нейтрально"
    assert at(5).signal.price_change == at(6).signal.price_change == 3
    assert at(6, B).signal.news_tone == 0


def test_out_of_order_and_gap():
    assert at(3, B).signal.direction == "мало данных"
    assert [e.close for e in at(4, B).snapshot.candles] == [200, 198]
    assert at(4, B).signal.price_change == -2
    assert [e.event_id for e in at(9, B).snapshot.candles] == ["BBB-1", "BBB-3"]
    assert at(9, B).signal.price_change is None
    assert at(9, B).signal.direction == "пропуск"


def test_reordering_and_late_older_version():
    old, correction = EVENTS[-2:]
    late = replace(old, first_seen_at=TICKS[6])
    events = (*EVENTS[:-2], late, correction)
    result = list(replay(events, TICKS, PAIRS))
    assert list(replay(reversed(events), TICKS, PAIRS)) == result
    assert result[-2].snapshot.news == (correction,)
    simultaneous = replace(old, first_seen_at=correction.first_seen_at)
    for stream in ((correction, simultaneous), (simultaneous, correction)):
        assert next(replay(stream, [TICKS[6]], (A,))).snapshot.news == (correction,)


def test_duplicates_rejected():
    with pytest.raises(ValueError, match="Повтор"):
        list(replay(EVENTS + (EVENTS[0],), TICKS, PAIRS))


@pytest.mark.parametrize("bad", [
    {"delay_ms": -1}, {"delay_ms": 0.1}, {"first_seen_at": None},
    {"first_seen_at": 1735812000}, {"published_at": TICKS[0].replace(tzinfo=None)},
    {"event_at": TICKS[0].astimezone(timezone(timedelta(hours=3)))},
    {"published_at": TICKS[-1]}, {"version": 0},
])
def test_bad_metadata(bad):
    with pytest.raises(ValueError):
        replace(EVENTS[-2], **bad)


def test_clock_requires_strictly_increasing_utc():
    for times in ((TICKS[1], TICKS[1]), reversed(TICKS), [TICKS[0].replace(tzinfo=None)]):
        with pytest.raises(ValueError):
            list(clock(times))


def test_outcome_fields_cannot_enter_snapshots():
    from dataclasses import asdict, dataclass

    @dataclass(frozen=True, slots=True, kw_only=True)
    class Labelled(Candle):
        future_return: int

    for outcome in (-10, 10):
        labelled = Labelled(**asdict(EVENTS[0]), future_return=outcome)
        with pytest.raises(TypeError, match="Candle или News"):
            list(replay([labelled], TICKS, PAIRS))
