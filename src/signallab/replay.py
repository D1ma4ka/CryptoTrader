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


def snapshots(
    events: Iterable[Record],
    times: Iterable[datetime],
    pairs: tuple[str, ...],
) -> Iterator[Snapshot]:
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
    # Для каждого такта нужны только два последних открытия, включая поздние правки.
    bars = {pair: {} for pair in pairs}
    news = {pair: {} for pair in pairs}
    occupied = {}
    intervals = {}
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
                if item.pair in bars and isinstance(item, Candle):
                    if intervals.setdefault(item.pair, item.minutes) != item.minutes:
                        raise ValueError("Нельзя смешивать интервалы одной пары")
                    if occupied.setdefault((item.pair, item.event_at), key) != key:
                        raise ValueError("Две свечи одной пары на один интервал")
                    recent = bars[item.pair]
                    recent[item.event_at] = item
                    if len(recent) > 2:
                        del recent[min(recent)]
                elif item.pair in news:
                    news[item.pair][key] = item
            pending = next(stream, None)

        for pair in pairs:
            candles = tuple(bars[pair][t] for t in sorted(bars[pair]))
            posts = sorted(news[pair].values(), key=lambda e: (e.event_at, e.source, e.event_id))
            yield Snapshot(at, pair, candles, tuple(posts))


def replay(
    events: Iterable[Record],
    times: Iterable[datetime],
    pairs: tuple[str, ...],
    strategy: Callable[[Snapshot], Signal] = decide,
) -> Iterator[Decision]:
    for snapshot in snapshots(events, times, pairs):
        yield Decision(snapshot, strategy(snapshot))
