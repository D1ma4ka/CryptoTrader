"""Единственный разрешённый раздел — встроенная синтетика за сутки."""

import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from importlib.resources import files

from .events import Candle, News, Record, check_interval

DAY = datetime(2025, 1, 2, tzinfo=UTC)
END = DAY + timedelta(days=1)
PAIRS = ("AAA/USDT", "BBB/USDT")
TICKS = tuple(
    DAY.replace(hour=10, minute=minute, second=second)
    for minute, second in (
        (2, 5), (2, 10), (2, 11), (2, 15), (2, 16),
        (2, 20), (2, 21), (3, 2), (3, 3), (4, 3),
    )
)


def load_day(start: datetime = DAY, end: datetime = END) -> tuple[tuple[Record, ...], str]:
    check_interval(start, end)
    if (start, end) != (DAY, END):
        raise PermissionError("Разрешён только встроенный синтетический раздел")
    package = files("signallab")
    content = package.joinpath("synthetic.json").read_bytes()
    digest = sha256(content).hexdigest()
    if digest != package.joinpath("synthetic.sha256").read_text().split()[0]:
        raise ValueError("Неверная контрольная сумма демонстрационных данных")
    records = []
    for row in json.loads(content):
        cls = {"candle": Candle, "news": News}[row.pop("kind")]
        for field in ("event_at", "first_seen_at", "published_at"):
            if field in row:
                row[field] = datetime.fromisoformat(row[field])
        record = cls(**row)
        if not start <= record.event_at <= record.available_at < end:
            raise ValueError("Версия вне синтетического раздела")
        records.append(record)
    return tuple(records), digest
