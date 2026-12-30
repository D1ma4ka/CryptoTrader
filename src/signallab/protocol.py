"""Параметры исследования и календарь, без доступа к рыночным данным."""

import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from importlib.resources import files
from itertools import islice

from .events import LOCK_START, check_interval


@dataclass(frozen=True, slots=True)
class Execution:
    fee_bps_per_side: int
    slippage_bps_per_side: int
    spread: str
    participation_bps: int
    latency_ms: int
    max_quote_age_ms: int

    def __post_init__(self):
        if self.spread != "bid_ask":
            raise ValueError("Ожидаются котировки bid/ask")
        for cost in (self.fee_bps_per_side, self.slippage_bps_per_side):
            if type(cost) is not int or not 0 <= cost < 10000:
                raise ValueError("Неверные издержки")
        for value in (self.participation_bps, self.latency_ms, self.max_quote_age_ms):
            if type(value) is not int or value <= 0:
                raise ValueError("Ожидается положительный лимит")
        if self.participation_bps > 10000:
            raise ValueError("Участие превышает 100%")


@dataclass(frozen=True, slots=True)
class Protocol:
    version: int
    history_start: datetime
    validation_start: datetime
    end_exclusive: datetime
    decision_minutes: int
    offset_seconds: int
    horizon_hours: int
    feature_delay_ms: int
    label_delay_ms: int
    inner_months: int
    historical_news: bool
    seed: int
    primary_metric: str
    secondary_metrics: tuple[str, ...]
    max_trials_per_fold: int
    execution: Execution

    def __post_init__(self):
        check_interval(self.history_start, self.validation_start)
        check_interval(self.validation_start, self.end_exclusive)
        if (self.history_start != datetime(2025, 1, 1, tzinfo=UTC)
                or self.validation_start != datetime(2026, 1, 1, tzinfo=UTC)
                or self.end_exclusive != LOCK_START or self.historical_news is not False):
            raise ValueError("Границы или источники нарушают протокол")
        for field in (self.version, self.decision_minutes, self.offset_seconds, self.horizon_hours,
                      self.feature_delay_ms, self.label_delay_ms, self.inner_months, self.max_trials_per_fold):
            if type(field) is not int or field < 1:
                raise ValueError("Нужны положительные целые параметры")
        if (self.version != 1 or self.decision_minutes != 60 or self.offset_seconds >= 3600
                or self.inner_months >= 12 or type(self.seed) is not int
                or not self.primary_metric or not self.secondary_metrics):
            raise ValueError("Некорректная конфигурация эксперимента")

    @property
    def horizon(self):
        return timedelta(hours=self.horizon_hours)

    @property
    def offset(self):
        return timedelta(seconds=self.offset_seconds)

    def trials(self, candidates):
        variants = tuple(islice(candidates, self.max_trials_per_fold + 1))
        if len(variants) > self.max_trials_per_fold:
            raise ValueError("Превышен бюджет вариантов окна")
        return variants


def load_protocol():
    raw = files("signallab").joinpath("experiment.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    data["execution"] = Execution(**data["execution"])
    data["secondary_metrics"] = tuple(data["secondary_metrics"])
    return Protocol(**data), sha256(raw).hexdigest()


@dataclass(frozen=True, slots=True)
class Window:
    train_start: datetime
    fit_at: datetime
    end: datetime

    def __post_init__(self):
        check_interval(self.train_start, self.fit_at)
        check_interval(self.fit_at, self.end)


def _shift(month, count):
    year, m = divmod(month.year * 12 + month.month - 1 + count, 12)
    return month.replace(year=year, month=m + 1)


def windows(config: Protocol, outer: Window | None = None) -> tuple[Window, ...]:
    if outer is None:
        start, end = config.validation_start, config.end_exclusive
    else:
        if outer not in windows(config):
            raise ValueError("Нужно внешнее окно этого протокола")
        end = outer.fit_at
        start = _shift(end, -config.inner_months)
    result = []
    while start < end:
        following = _shift(start, 1)
        result.append(Window(config.history_start, start, following))
        start = following
    return tuple(result)
