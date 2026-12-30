"""Локальный виртуальный режим. Публичный REST-опрос только для чтения."""

import argparse
import fcntl
import json
import sqlite3
import time
from urllib.error import HTTPError, URLError
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

from .baselines import CASH, costs
from .broker import Broker, Intent, Quote, Rules, round_step
from .events import check_instant, check_interval
from .market import INFO, number
from .protocol import load_protocol
from .public import get, log, now
from .split_demo import encode

ROOT = Path("data/paper")
SYMBOL = "BTCUSDT"
URL = "https://data-api.binance.vision/api/v3/ticker/24hr?symbol=" + SYMBOL


def instruments(fetch=get):
    check_instant(now())
    info, = json.loads(fetch(INFO + SYMBOL))["symbols"]
    if info["symbol"] != SYMBOL or not info["isSpotTradingAllowed"] or info["status"] != "TRADING":
        raise ValueError("Спотовая торговля недоступна")
    filters = {f["filterType"]: f for f in info["filters"]}
    lot = filters["LOT_SIZE"]
    minimum = filters.get("NOTIONAL") or filters["MIN_NOTIONAL"]
    return Rules(number(lot["stepSize"]), number(filters["PRICE_FILTER"]["tickSize"]),
                 number(lot["minQty"]), number(lot["maxQty"]), number(minimum["minNotional"]))


@dataclass(frozen=True)
class Tick:
    event: datetime
    received: datetime
    bid: D
    ask: D
    volume: D
    restart: bool = False

    @classmethod
    def parse(cls, raw):
        o = json.loads(raw)
        return cls(datetime.fromisoformat(o["event"]), datetime.fromisoformat(o["received"]),
                   D(o["bid"]), D(o["ask"]), D(o["volume"]), o["restart"])


def poll(restart, fetch=get, clock=now):
    start = clock()
    check_instant(start)
    # 24-часовой ответ включает данные до момента опроса.
    check_interval(start - timedelta(days=1, minutes=1), start)
    obj = json.loads(fetch(URL))
    received = clock()
    check_instant(received)
    stamp = obj["closeTime"]
    if obj["symbol"] != SYMBOL or type(stamp) is not int or len(str(stamp)) != 13:
        raise ValueError("Неверная пара или единицы времени")
    event = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=stamp)
    check_instant(event)
    check_interval(event - timedelta(days=1, minutes=1), event)
    if event > received:
        raise ValueError("Проверьте синхронизацию часов UTC")
    return Tick(event, received, number(obj["bidPrice"]), number(obj["askPrice"]),
                min(number(obj["bidQty"]), number(obj["askQty"])), restart)


class Session:
    def __init__(self, rules):
        config, _ = load_protocol()
        self.broker = Broker(CASH, {SYMBOL: rules}, costs(config))
        self.rules = rules
        self.last = None

    def step(self, tick):
        key = tick.event.isoformat()
        if self.last and tick.event <= self.last.event:
            return None
        gap = self.broker.costs.max_age
        warmup = (tick.restart or not self.last or tick.received - self.last.received > gap
                  or self.last.received - self.last.event > gap)
        # При восстановлении пропущенные исполнения не моделируются.
        if warmup and self.last:
            self.broker.cancel_pending(SYMBOL)
        quote = Quote(key, SYMBOL, tick.event, tick.received, tick.bid, tick.ask, tick.volume)
        entry = self.broker.on_event(quote)
        position = entry.balances[0]
        action = None
        reason = "прогрев" if warmup else "ожидание"
        if entry.status == "delayed":
            reason = "задержка"
        elif not warmup and not position.pending and not entry.fill:
            if not position.quantity and tick.bid > self.last.bid:
                qty = round_step(self.broker.cash / 4 / tick.ask, self.rules.lot)
                if qty:
                    action = ("buy", qty)
            elif position.quantity and tick.bid < self.last.bid:
                action = ("sell", position.quantity)
        if action:
            decision = tick.received + timedelta(milliseconds=1)
            entry = self.broker.on_event(Intent(key, SYMBOL, decision, *action))
            reason = action[0]
        self.last = tick
        return dict(at=tick.received, id=key, bid=tick.bid, ask=tick.ask, reason=reason,
                    status=entry.status, equity=entry.equity, cash=entry.cash, fees=entry.fees,
                    position=entry.balances[0].quantity, pending=asdict(entry.balances[0].pending)
                    if entry.balances[0].pending else None, fill=asdict(entry.fill) if entry.fill else None)


class Journal:
    def __init__(self, db, rules=None):
        self.db = db
        db.execute("CREATE TABLE IF NOT EXISTS setup (id INTEGER PRIMARY KEY, payload TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS ticks (id TEXT PRIMARY KEY, raw TEXT, result TEXT)")
        saved = db.execute("SELECT payload FROM setup WHERE id=1").fetchone()
        config = load_protocol()[1]
        if saved:
            params = json.loads(saved[0])
            old = Rules(**{k: D(v) for k, v in params["rules"].items()})
            if params["config"] != config or (rules and old != rules):
                raise ValueError("Изменились правила или протокол. Нужна проверка.")
            rules = old
        elif rules:
            with db:
                db.execute("INSERT INTO setup VALUES (1,?)",
                           (encode(dict(config=config, rules=asdict(rules))),))
        else:
            raise ValueError("Пока нет записи потока")
        self.session = Session(rules)
        self.latest = None
        for key, raw, expected in db.execute("SELECT id,raw,result FROM ticks ORDER BY rowid"):
            tick = Tick.parse(raw)
            if key != tick.event.isoformat():
                raise ValueError("ID расходится с журналом")
            self.latest = self.session.step(tick)
            if encode(self.latest) != expected:
                raise ValueError("Повтор расходится с журналом. Опрос остановлен.")

    def append(self, tick):
        result = self.session.step(tick)
        if result is not None:
            with self.db:
                self.db.execute("INSERT INTO ticks VALUES (?,?,?)",
                                (result["id"], encode(asdict(tick)), encode(result)))
            self.latest = result
        return result


def run(root, command, samples):
    root.mkdir(exist_ok=True, parents=True)
    pause = root / "PAUSED"
    if command == "pause":
        pause.touch()
        return "Пауза включена"
    if command == "resume":
        pause.unlink(missing_ok=True)
        return "Пауза снята. Запустите опрос заново."
    if command == "live" and pause.exists():
        return "Пауза включена"
    with (root / "writer.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = sqlite3.connect(root / "stream.sqlite")
        try:
            journal = Journal(db, instruments() if command == "live" else None)
            if command == "replay":
                return encode(journal.latest)
            restart = True
            failures = 0
            for i in range(samples):
                if pause.exists():
                    break
                try:
                    if i and (restart or i % 30 == 0) and instruments() != journal.session.rules:
                        raise ValueError("Изменились правила")
                    tick = poll(restart)
                except (URLError, TimeoutError, ConnectionError) as exc:
                    cause = getattr(exc, "reason", exc)
                    transient = (isinstance(cause, (TimeoutError, ConnectionError))
                                 or isinstance(exc, HTTPError) and exc.code in (502, 503, 504))
                    failures += 1
                    if not transient or failures >= 4 or i + 1 == samples:
                        raise
                    restart = True
                    delay = 2 ** failures
                    log(root / "sessions.jsonl", error=str(exc), retry_seconds=delay)
                    time.sleep(delay)
                    continue
                failures = 0
                if pause.exists():
                    break
                result = journal.append(tick)
                if result:
                    restart = False
                    print(encode(result), flush=True)
                if i + 1 < samples:
                    time.sleep(2)
            return "Опрос завершён"
        finally:
            db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["live", "pause", "resume", "replay"])
    parser.add_argument("--samples", type=int, default=60)
    args = parser.parse_args()
    if not 1 <= args.samples <= 43200:
        parser.error("Допустимо от 1 до 43200 запросов")
    try:
        log(ROOT / "sessions.jsonl", command=args.command, samples=args.samples,
            config=load_protocol()[1], source=URL)
        print(run(ROOT, args.command, args.samples))
    except (ValueError, KeyError, OSError, sqlite3.Error) as e:
        log(ROOT / "sessions.jsonl", error=str(e))
        raise SystemExit(f"Остановлено: {e}") from e


if __name__ == "__main__":
    main()
