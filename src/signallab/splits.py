"""Разбиение по тактам. В проверку передаются только признаки."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from .events import Candle
from .features import Features
from .protocol import Protocol, Window
from .targets import Example, known_examples


@dataclass(frozen=True, slots=True)
class Split:
    window: Window
    train: tuple[Example, ...]
    validation: tuple[Features, ...]
    purged: int
    unavailable: int


def split(rows: Iterable[Features], outcomes: Iterable[Candle], window: Window,
          config: Protocol) -> Split:
    if window.train_start < config.history_start or window.end > config.end_exclusive:
        raise PermissionError("Окно вне допустимой истории")
    unique = {}
    for row in rows:
        if not window.train_start <= row.decision_at < window.end:
            continue
        row.validate(config)
        if row.key in unique:
            raise ValueError("Повтор пары на одном такте")
        unique[row.key] = row

    candidates, validation = [], []
    purged = 0
    for key in sorted(unique):
        row = unique[key]
        if row.decision_at >= window.fit_at:
            validation.append(row)
        elif row.current.closed_at + config.horizon >= window.fit_at:
            # Включаем правый конец интервала цели, даже если он совпал с fit.
            purged += 1
        else:
            candidates.append(row)

    known = known_examples(candidates, outcomes, window.fit_at, config)
    expected = Counter(row.decision_at for row in candidates)
    ready = Counter(item.features.decision_at for item in known)
    complete = {at for at, count in expected.items() if ready[at] == count}
    train = tuple(item for item in known if item.features.decision_at in complete)
    return Split(window, train, tuple(validation), purged, len(candidates) - len(train))
