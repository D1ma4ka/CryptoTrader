"""Временные границы и неизменяемые версии входных данных."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

LOCK_START = datetime(2026, 7, 1, tzinfo=UTC)
LOCK_END = datetime(2026, 12, 1, tzinfo=UTC)
BAR = timedelta(minutes=1)


def require_utc(at: datetime) -> None:
    if type(at) is not datetime or at.tzinfo is not UTC:
        raise ValueError("Ожидается время с явной зоной UTC")


def check_interval(start: datetime, end: datetime) -> None:
    """Интервал [start, end). Проверять до любого чтения раздела."""
    require_utc(start)
    require_utc(end)
    if start >= end:
        raise ValueError("Пустой или обратный интервал")
    if start < LOCK_END and end > LOCK_START:
        raise PermissionError("Защищённое окно закрыто")


def check_instant(at: datetime) -> None:
    require_utc(at)
    if LOCK_START <= at < LOCK_END:
        raise PermissionError("Метка попадает в защищённое окно")


@dataclass(frozen=True, slots=True, kw_only=True)
class Event:
    source: str
    event_id: str
    version: int
    pair: str
    event_at: datetime
    first_seen_at: datetime
    delay_ms: int

    def __post_init__(self) -> None:
        for field in (self.source, self.event_id, self.pair):
            if type(field) is not str or not field.strip():
                raise ValueError("Нужны источник, ID и пара")
        if type(self.version) is not int or self.version < 1:
            raise ValueError("Версия должна быть положительным целым")
        if type(self.delay_ms) is not int or self.delay_ms < 0:
            raise ValueError("Задержка задаётся целыми миллисекундами ≥ 0")
        check_instant(self.event_at)
        check_instant(self.first_seen_at)
        check_instant(self.available_at)

    @property
    def available_at(self) -> datetime:
        return self.first_seen_at + timedelta(milliseconds=self.delay_ms)


@dataclass(frozen=True, slots=True, kw_only=True)
class Candle(Event):
    close: int  # целые условные единицы синтетической цены
    minutes: int = 1

    @property
    def closed_at(self) -> datetime:
        return self.event_at + self.minutes * BAR

    def __post_init__(self) -> None:
        Event.__post_init__(self)
        if type(self.minutes) is not int or self.minutes not in (1, 60):
            raise ValueError("Разрешены только 1m и 1h")
        check_interval(self.event_at, self.closed_at)
        check_instant(self.closed_at)
        if self.event_at.minute % self.minutes or self.event_at.second or self.event_at.microsecond:
            raise ValueError("Открытие должно совпадать с началом интервала")
        if self.first_seen_at < self.closed_at:
            raise ValueError("Итоговая цена получена до закрытия")
        if type(self.close) is not int or self.close <= 0:
            raise ValueError("Нужна положительная цена в целых единицах")


@dataclass(frozen=True, slots=True, kw_only=True)
class News(Event):
    published_at: datetime  # публикация именно этой версии
    original_zone: str
    time_origin: str
    tone: int

    def __post_init__(self) -> None:
        Event.__post_init__(self)
        check_instant(self.published_at)
        if not self.event_at <= self.published_at <= self.first_seen_at:
            raise ValueError("Неверная хронология новости")
        if (
            type(self.original_zone) is not str or self.original_zone != "UTC"
            or type(self.time_origin) is not str or not self.time_origin.strip()
        ):
            raise ValueError("Для демо нужны UTC и происхождение меток")
        if type(self.tone) is not int or self.tone not in (-1, 0, 1):
            raise ValueError("Недопустимый тон новости")


type Record = Candle | News


@dataclass(frozen=True, slots=True)
class Snapshot:
    decision_at: datetime
    pair: str
    candles: tuple[Candle, ...]
    news: tuple[News, ...]
