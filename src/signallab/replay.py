"""Движок владеет потоком, стратегия получает только снимок одной пары."""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime

from .events import Candle, News, Record, Snapshot, check_instant, check_interval
from .strategy import Signal, decide


@dataclass(frozen=True, slots=True)
class Decision:
    snapshot: Snapshot
    signal: Signal


def clock(times: Iterable[datetime]) -> Iterator[datetime]:
    previous = None
    for at in times:
        check_instant(at)
        if previous is not None:
            check_interval(previous, at)
        yield at
        previous = at


def replay(
    events: Iterable[Record],
    times: Iterable[datetime],
    pairs: tuple[str, ...],
    strategy: Callable[[Snapshot], Signal] = decide,
) -> Iterator[Decision]:
    if any(type(pair) is not str or not pair for pair in pairs) or len(set(pairs)) != len(pairs):
        raise ValueError("Нужны уникальные названия пар")

    def availability(item: Record) -> datetime:
        # Не допускаем расширенные записи с полями исходов или меток.
        if type(item) not in (Candle, News):
            raise TypeError("Ожидается только Candle или News")
        return item.available_at

    # Без удостоверенной последовательности равенство с тактом не даёт доступа.
    stream = iter(sorted(events, key=availability))
    pending = next(stream, None)
    visible: dict[tuple, Record] = {}
    seen = set()
    for at in clock(times):
        while pending is not None and pending.available_at < at:
            item = pending
            key = (type(item), item.pair, item.source, item.event_id)
            revision = (*key, item.version)
            if revision in seen:
                raise ValueError("Повтор ID и версии")
            seen.add(revision)
            old = visible.get(key)
            if old is not None and old.event_at != item.event_at:
                raise ValueError("Версия изменила время исходного события")
            if old is None or item.version > old.version:
                visible[key] = item
            pending = next(stream, None)

        for pair in pairs:
            known = sorted(
                (e for e in visible.values() if e.pair == pair),
                key=lambda e: (e.event_at, e.source, e.event_id),
            )
            bars = tuple(e for e in known if isinstance(e, Candle))
            if len({bar.event_at for bar in bars}) != len(bars):
                raise ValueError("Две свечи одной пары на одну минуту")
            news = tuple(e for e in known if isinstance(e, News))
            snapshot = Snapshot(at, pair, bars[-2:], news)
            yield Decision(snapshot, strategy(snapshot))
