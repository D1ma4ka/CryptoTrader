"""Офлайн-проверка границ T05 на двух искусственных инструментах."""

import json
from dataclasses import asdict, replace
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

from .__main__ import code_digest
from .events import Candle
from .features import extract
from .fixture import PAIRS
from .protocol import load_protocol, windows
from .replay import snapshots
from .splits import split

HOUR = timedelta(hours=1)


def sample(config):
    bars, ticks = [], []
    for window in windows(config):
        for h in range(-10, 7):
            end = window.fit_at + h * HOUR
            if -8 <= h <= 2:
                ticks.append(end + config.offset)
            for i, pair in enumerate(PAIRS):
                # Один исход приходит после fit, другой позднее исправляется.
                late = i == 1 and h == -1
                seen = window.fit_at + timedelta(seconds=1) if late else end + timedelta(seconds=1)
                bar = Candle(source="synthetic-t05", event_id=f"{pair}-{end.isoformat()}",
                             version=1, pair=pair, event_at=end - HOUR, first_seen_at=seen,
                             delay_ms=1000, close=100 + i * 100 + h, minutes=60)
                bars.append(bar)
                if i == 0 and h == -2:
                    bars.append(replace(bar, version=2, first_seen_at=window.fit_at, close=103))
    return tuple(bars), tuple(ticks)


def encode(value):
    return json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)


def demo():
    config, digest = load_protocol()
    bars, ticks = sample(config)
    rows = tuple(row for s in snapshots(bars, ticks, PAIRS) if (row := extract(s, config)))
    results = []
    for window in windows(config):
        fold = split(rows, bars, window, config)
        results.append({
            "window": asdict(window), "inner": [asdict(w) for w in windows(config, window)],
            "train": len(fold.train), "validation": len(fold.validation),
            "purged": fold.purged, "unavailable": fold.unavailable,
            "train_sha256": sha256(encode([asdict(e) for e in fold.train]).encode()).hexdigest(),
            "validation_sha256": sha256(
                encode([asdict(f) for f in fold.validation]).encode()
            ).hexdigest(),
        })
    payload = encode(dict(bars=[asdict(b) for b in bars], ticks=ticks))
    return dict(dataset="СИНТЕТИКА", code_sha256=code_digest(), config_sha256=digest,
                data_sha256=sha256(payload.encode()).hexdigest(), protocol=asdict(config),
                model=None, trials=[], fees=None, folds=results)


def main():
    report = demo()
    path = Path("runs/splits.jsonl")
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(encode(report) + "\n")
    print("СИНТЕТИКА · без обучения и сделок ·", path)
    for result in report["folds"]:
        print(result["window"]["fit_at"].date(), "обучение", result["train"],
              "проверка", result["validation"], "пересечение", result["purged"],
              "не готовы", result["unavailable"])


if __name__ == "__main__":
    main()
