"""Детерминированный пример исполнения одного сигнала T01."""

import json
from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

from .__main__ import code_digest, trace
from .broker import Broker, Costs, Intent, Quote, Rules
from .fixture import PAIRS, TICKS, load_day
from .replay import replay


def encode(obj):
    return json.dumps(obj, default=str, sort_keys=True, ensure_ascii=False)


def simulate():
    events, digest = load_day()
    pair, at = PAIRS[0], TICKS[0]
    decision = next(replay(events, (at,), (pair,)))
    rules = Rules(D("1"), D("0.01"), D("1"), D("10"), D("5"))
    costs = Costs(D("0.001"), D("0.001"), D("0.5"), timedelta(seconds=2), timedelta(seconds=5))
    initial = D("1000")

    def quote(seconds, bid, volume):
        t = at + timedelta(seconds=seconds)
        return Quote(f"q{seconds}", pair, t, t, D(bid), D(bid + 1), D(volume))

    stream = [quote(-1, 100, 4)]
    if decision.signal.direction == "рост":
        stream.append(Intent("entry", pair, at, "buy", D(2), D(97)))
    stream.extend([quote(2, 100, 4), quote(3, 100, 2), quote(4, 100, 2),
                   quote(5, 96, 4), quote(7, 95, 4), quote(14, 90, 4)])
    broker = Broker(initial, {pair: rules}, costs)
    return {
        "dataset": "СИНТЕТИКА", "code_sha256": code_digest(), "fixture_sha256": digest,
        "stream_sha256": sha256(encode([asdict(e) for e in stream]).encode()).hexdigest(),
        "strategy": "price-and-tone-v1/first-tick", "seed": None, "model": None,
        "start": stream[0].event_at, "last": stream[-1].event_at, "initial_cash": initial,
        "rules": asdict(rules), "costs": asdict(costs), "decision": trace(decision),
        "entries": [asdict(entry) for entry in broker.replay(stream)],
    }


def main():
    report = simulate()
    path = Path("runs/broker.jsonl")
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(encode(report) + "\n")
    print("СИНТЕТИКА · виртуальный спот ·", path)
    for entry in report["entries"]:
        print(entry["event"]["id"], entry["status"], "остаток", entry["balances"][0]["quantity"],
              "деньги", entry["cash"], "комиссии", entry["fees"], "капитал", entry["equity"])


if __name__ == "__main__":
    main()
