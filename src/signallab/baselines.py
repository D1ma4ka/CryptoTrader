"""Одинаковые синтетические котировки и брокер для всех вариантов."""

from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from random import Random

from .__main__ import code_digest
from .broker import Broker, Costs, Intent, Quote, Rules, round_step
from .events import Candle
from .features import extract
from .fixture import PAIRS
from .protocol import load_protocol, windows
from .replay import snapshots
from .split_demo import HOUR, encode

CASH = D("10000")
LOT = D("0.001")
RULES = Rules(LOT, D("0.01"), LOT, D("1000"), D("1"))
BASES = ("cash", "hold", "passive", "trend")


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def costs(protocol):
    c = protocol.execution
    return Costs(D(c.fee_bps_per_side) / 10000, D(c.slippage_bps_per_side) / 10000,
                 D(c.participation_bps) / 10000, timedelta(milliseconds=c.latency_ms),
                 timedelta(milliseconds=c.max_quote_age_ms))


def fixture(protocol):
    """По 48 решений в начале девяти месяцев. За пределами фрагментов котировок нет."""
    rng = Random(protocol.seed)
    outer = windows(protocol)
    prices = [1000, 1700]
    bars, ticks = [], []
    for window in (*windows(protocol, outer[0]), *outer):
        for h in range(54):
            end = window.fit_at + (h + 1) * HOUR
            if 1 <= h <= 48:
                ticks.append(end + protocol.offset)
            for i, pair in enumerate(PAIRS):
                drift = 5 if ((h // 9) + i) % 2 == 0 else -4
                prices[i] += drift + rng.randint(-10, 10)
                bars.append(Candle(source="synthetic-v1", event_id=f"{pair}-{end.isoformat()}",
                                   version=1, pair=pair, event_at=end - HOUR,
                                   first_seen_at=end + timedelta(seconds=1), delay_ms=1000,
                                   close=prices[i], minutes=60))
    rows = tuple(f for s in snapshots(bars, ticks, PAIRS) if (f := extract(s, protocol)))
    return tuple(bars), rows


def quote(row, seconds):
    at = row.decision_at + timedelta(seconds=seconds)
    if row.current.available_at >= at:
        raise ValueError("Цена ещё не была доступна на момент котировки")
    price = D(row.current.close)
    return Quote(f"{row.current.event_id}:{seconds}", row.current.pair, at, at, price,
                 price + D("0.20"), D("1000"))


def signal(name, row):
    if name == "cash":
        return False, "Капитал остаётся в деньгах"
    if name == "hold":
        return row.current.pair == PAIRS[0], "Удержание первого актива"
    if name == "passive":
        return True, "Пассивная корзина равных начальных долей"
    if name == "trend":
        return row.return_1h > 0, "Положительное изменение за час" if row.return_1h > 0 else "Нет роста за час"
    raise ValueError("Неизвестный вариант")


def simulate(name, rows, protocol, predict=None):
    """Только синтетическая модель котировок. На каждом такте известен текущий close."""
    broker = Broker(CASH, {p: RULES for p in PAIRS}, costs(protocol))
    trace, monthly = [], {}
    held = set()
    for at, group in groupby(sorted(rows, key=lambda x: x.key), key=lambda x: x.decision_at):
        batch = list(group)
        if not protocol.validation_start <= at < protocol.end_exclusive:
            raise ValueError("Вне проверки")
        if len(set(r.key for r in batch)) != len(batch):
            raise ValueError("Повтор строки")
        month = at.strftime("%Y-%m")
        stats = monthly.setdefault(month, dict(start=broker.equity, peak=broker.equity,
                                    drawdown=D(0), trades=0, turnover=D(0), fees=D(0),
                                    exposure=D(0), steps=0))
        for row in batch:
            row.validate(protocol)
            if row.current.source != "synthetic-v1" or row.current.pair not in PAIRS:
                raise ValueError("Требуется синтетика")
            mark = broker.on_event(quote(row, -1))
        balances = {b.pair: b for b in mark.balances}
        decisions = []
        for row in batch:
            pair = row.current.pair
            long, reason = predict(row) if predict else signal(name, row)
            position = balances[pair].quantity
            side = "wait"
            if long and not position and (name not in ("passive", "hold") or pair not in held):
                side = "buy"
            elif not long and position:
                side = "sell"
            action = None
            if side != "wait":
                budget = CASH * {"hold": D("0.98"), "passive": D("0.125")}.get(name, D("0.25"))
                qty = position if side == "sell" else round_step(budget / row.current.close, LOT)
                action = broker.on_event(Intent(row.current.event_id, pair, at, side, qty))
            decisions.append(dict(pair=pair, side=side, reason=reason,
                                  status=action.status if action else "wait",
                                  order=asdict(action.event) if action else None,
                                  change=float(row.return_1h), price=row.current.close,
                                  previous=row.previous.close, ready_at=row.ready_at,
                                  sources=[asdict(c) | {"available_at": c.available_at}
                                           for c in (row.previous, row.current)]))
        for row, decision in zip(batch, decisions):
            result = broker.on_event(quote(row, 3))
            if decision["status"] == "queued":
                decision["status"] = result.status
            fill = result.fill
            decision["fill"] = asdict(fill) if fill else None
            if fill:
                held.add(fill.pair)
                stats["trades"] += 1
                stats["turnover"] += fill.quantity * fill.price
                stats["fees"] += fill.fee
        equity = result.equity
        stats["end"] = equity
        stats["net"] = equity / stats["start"] - 1
        stats["peak"] = max(stats["peak"], equity)
        stats["drawdown"] = max(stats["drawdown"], 1 - equity / stats["peak"])
        stats["exposure"] += (equity - result.cash) / equity
        stats["steps"] += 1
        trace.append(dict(at=at, equity=equity, cash=result.cash, fees=result.fees,
                          positions={b.pair: b.quantity for b in result.balances},
                          decisions=decisions))
    for stats in monthly.values():
        stats["exposure"] /= stats["steps"]
    return dict(name=name, monthly=monthly, trace=trace, equity=broker.equity, fees=broker.fees)


def manifest(config, checksum, bars):
    return dict(dataset="СИНТЕТИКА", code_sha256=code_digest(), config_sha256=checksum,
                protocol=asdict(config), data_sha256=digest([asdict(b) for b in bars]),
                rules=asdict(RULES), initial=CASH, costs=asdict(costs(config)))


def compare():
    config, checksum = load_protocol()
    bars, rows = fixture(config)
    validation = [r for r in rows if r.decision_at >= config.validation_start]
    return manifest(config, checksum, bars) | {
        "runs": {name: simulate(name, validation, config) for name in BASES}
    }


def save_run(name, report):
    path = Path("runs") / f"{name}.jsonl"
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(encode(report) + "\n")
    print("СИНТЕТИКА ·", path)


if __name__ == "__main__":
    report = compare()
    save_run("baselines", report)
    for name, run in report["runs"].items():
        print(name, run["equity"], run["fees"])
