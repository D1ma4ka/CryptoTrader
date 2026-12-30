"""Один и тот же критерий для настоящего движка и заведомо неверных признаков."""

from dataclasses import replace
from datetime import timedelta

import pytest

from signallab.events import Candle, News
from signallab.fixture import PAIRS, TICKS, load_day
from signallab.replay import replay
from signallab.strategy import decide

EVENTS, _ = load_day()


def run(events, ticks):
    return tuple(replay(events, ticks, PAIRS))


def assert_prefix(runner, events, cutoff):
    prefix = tuple(e for e in events if e.available_at < cutoff)
    ticks = tuple(t for t in TICKS if t <= cutoff)
    expected = runner(prefix, ticks)
    actual = tuple(d for d in runner(events, TICKS) if d.snapshot.decision_at <= cutoff)
    assert actual == expected, "утечка в префикс"
    return expected


@pytest.mark.parametrize("cutoff", [TICKS[i] for i in (0, 1, 3, 5, 6, 7, 8)])
def test_prefix(cutoff):
    baseline = assert_prefix(run, EVENTS, cutoff)
    past = tuple(e for e in EVENTS if e.available_at < cutoff)
    future = tuple(e for e in EVENTS if e.available_at >= cutoff)
    changed = tuple(
        replace(e, close=e.close + 500) if isinstance(e, Candle) else replace(e, tone=-e.tone)
        for e in future
    )
    later = cutoff + timedelta(seconds=1)
    # Старые события с поздней доставкой, в том числе новые версии обоих типов.
    extra = (
        replace(EVENTS[0], version=2, first_seen_at=later, close=888),
        replace(EVENTS[-2], event_id="late", first_seen_at=later),
        replace(EVENTS[-2], version=3, first_seen_at=later, tone=0),
    )
    for variant in (past, past + changed, EVENTS + extra):
        assert assert_prefix(run, variant, cutoff) == baseline


@pytest.mark.parametrize("leak", ["future_price", "late_edit"])
def test_negative_control(leak):
    # Ошибка существует только здесь. Стратегия получает тайный доступ ко всему потоку.
    def broken(events, ticks):
        def peek(snapshot):
            result = decide(snapshot)
            for e in events:
                if e.pair != snapshot.pair or e.available_at <= snapshot.decision_at:
                    continue
                if leak == "future_price" and isinstance(e, Candle):
                    return replace(result, price_change=e.close - snapshot.candles[-1].close)
                if leak == "late_edit" and isinstance(e, News) and e.version == 2:
                    return replace(result, news_tone=e.tone)
            return result

        return tuple(replay(events, ticks, PAIRS, peek))

    with pytest.raises(AssertionError, match="утечка в префикс"):
        assert_prefix(broken, EVENTS, TICKS[2])
