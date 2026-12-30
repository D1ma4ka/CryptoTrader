"""Офлайн-демо и воспроизводимый журнал попыток."""

import json
from dataclasses import asdict
from hashlib import sha256
from importlib.resources import files
from pathlib import Path

from .events import BAR, Candle
from .fixture import DAY, END, PAIRS, TICKS, load_day
from .replay import Decision, replay


def trace(decision: Decision) -> dict:
    snapshot = decision.snapshot
    inputs = []
    for item in (*snapshot.candles, *snapshot.news):
        row = dict(asdict(item), available_at=item.available_at)
        if isinstance(item, Candle):
            row["closed_at"] = item.closed_at
        inputs.append(row)
    return {
        "decision_at": snapshot.decision_at,
        "pair": snapshot.pair,
        "inputs": inputs,
        "signal": asdict(decision.signal),
    }


def code_digest() -> str:
    package = files("signallab")
    code = sha256()
    for path in sorted(package.iterdir(), key=lambda p: p.name):
        if path.name.endswith(".py"):
            code.update(path.name.encode() + b"\0" + path.read_bytes())
    return code.hexdigest()


def demo() -> dict:
    events, digest = load_day()
    return {
        "dataset": "СИНТЕТИКА",
        "data_sha256": digest,
        "code_sha256": code_digest(),
        "config": {
            "start": DAY,
            "end_exclusive": END,
            "pairs": PAIRS,
            "ticks": TICKS,
            "bar_seconds": int(BAR.total_seconds()),
            "ties": "defer",
        },
        "strategy": "price-and-tone-v1",
        "model": None,
        "seed": None,
        "fees": None,
        "decisions": [trace(d) for d in replay(events, TICKS, PAIRS)],
    }


def main() -> None:
    report = demo()
    encoded = json.dumps(report, default=lambda at: at.isoformat(), ensure_ascii=False, sort_keys=True)
    journal = Path("runs/demo.jsonl")
    journal.parent.mkdir(exist_ok=True)
    with journal.open("a", encoding="utf-8") as output:
        output.write(encoded + "\n")
    print("СИНТЕТИКА · без сделок · полная трасса в", journal)
    for row in report["decisions"]:
        signal = row["signal"]
        change = signal["price_change"]
        print(
            row["decision_at"].isoformat(), row["pair"], signal["direction"],
            "Δцены", "—" if change is None else change, "тон", signal["news_tone"],
        )
        for item in row["inputs"]:
            print(
                f"  {item['source']}/{item['event_id']} v{item['version']}",
                "событие", item["event_at"].isoformat(),
                "доступно", item["available_at"].isoformat(),
            )


if __name__ == "__main__":
    main()
