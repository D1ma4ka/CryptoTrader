"""Ценовые признаки зависят только от снимка T01 и фиксированных параметров."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction

from .events import Candle, Snapshot, check_instant
from .protocol import Protocol


@dataclass(frozen=True, slots=True)
class Features:
    decision_at: datetime
    previous: Candle
    current: Candle
    ready_at: datetime

    @property
    def key(self):
        return self.decision_at, self.current.pair

    def validate(self, config: Protocol):
        snap = Snapshot(self.decision_at, self.current.pair, (self.previous, self.current), ())
        if extract(snap, config) != self:
            raise ValueError("Неверное происхождение признаков")

    @property
    def return_1h(self):
        return Fraction(self.current.close, self.previous.close) - 1


def extract(snapshot: Snapshot, config: Protocol) -> Features | None:
    at = snapshot.decision_at
    check_instant(at)
    if not config.history_start <= at < config.end_exclusive:
        raise PermissionError("Такт вне периода разработки")
    hour = at.replace(minute=0, second=0, microsecond=0)
    if at != hour + config.offset:
        raise ValueError("Такт вне сетки решений")
    if len(snapshot.candles) != 2:
        return None
    previous, current = snapshot.candles
    for bar in snapshot.candles:
        if (type(bar) is not Candle or bar.pair != snapshot.pair
                or bar.minutes != config.decision_minutes or bar.available_at >= at):
            raise ValueError("Нарушена граница входных данных")
    if (previous.closed_at != current.event_at or current.closed_at != hour
            or previous.source != current.source or previous.event_at < config.history_start):
        return None
    ready = max(previous.available_at, current.available_at) + timedelta(
        milliseconds=config.feature_delay_ms
    )
    if ready >= at:
        return None
    return Features(at, previous, current, ready)
