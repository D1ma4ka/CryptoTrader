"""Генератор исходов. Доступен только при подготовке обучения и оценке."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction

from .events import Candle, check_interval
from .features import Features
from .protocol import Protocol


@dataclass(frozen=True, slots=True)
class Target:
    end_at: datetime
    ready_at: datetime
    candle: Candle
    return_value: Fraction


@dataclass(frozen=True, slots=True)
class Example:
    features: Features
    target: Target


def known_examples(
    rows: Iterable[Features], outcomes: Iterable[Candle], cutoff: datetime, config: Protocol,
) -> tuple[Example, ...]:
    """Выбирает последнюю уже рассчитанную версию цели строго до cutoff."""
    check_interval(config.history_start, cutoff)
    if cutoff > config.end_exclusive:
        raise PermissionError("Недопустимый срез меток")
    delay = timedelta(milliseconds=config.label_delay_ms)
    visible = {}
    seen = set()
    for candle in outcomes:
        if type(candle) is not Candle or candle.minutes != config.decision_minutes:
            raise ValueError("Ожидается часовая свеча")
        if candle.event_at < config.history_start or candle.closed_at >= cutoff:
            continue
        if candle.available_at + delay >= cutoff:
            continue
        key = candle.source, candle.pair, candle.closed_at
        if (key, candle.version) in seen:
            raise ValueError("Дублирующаяся версия цели")
        seen.add((key, candle.version))
        old = visible.get(key)
        if old is not None and old.event_id != candle.event_id:
            raise ValueError("Конфликт ID для одного закрытия")
        if old is None or old.version < candle.version:
            visible[key] = candle

    examples = []
    for row in rows:
        end = row.current.closed_at + config.horizon
        if end >= cutoff or row.decision_at >= cutoff:
            continue
        row.validate(config)
        candle = visible.get((row.current.source, row.current.pair, end))
        if candle is None:
            continue
        # Знаменатель зафиксирован в момент решения, даже при поздней правке базы.
        value = Fraction(candle.close, row.current.close) - 1
        target = Target(end, candle.available_at + delay, candle, value)
        examples.append(Example(row, target))
    return tuple(examples)
