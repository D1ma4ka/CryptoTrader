"""Только функции от уже доступного снимка."""

from dataclasses import dataclass

from .events import BAR, Snapshot


@dataclass(frozen=True, slots=True)
class Signal:
    price_change: int | None
    news_tone: int
    direction: str


def decide(snapshot: Snapshot) -> Signal:
    tone = sum(item.tone for item in snapshot.news)
    candles = snapshot.candles
    if len(candles) < 2:
        return Signal(None, tone, "мало данных")
    previous, current = candles[-2:]
    age = snapshot.decision_at - current.closed_at
    if previous.closed_at != current.event_at or age >= current.minutes * BAR:
        return Signal(None, tone, "пропуск")
    change = current.close - previous.close
    score = (change > 0) - (change < 0) + tone
    return Signal(change, tone, "рост" if score > 0 else "спад" if score < 0 else "нейтрально")
