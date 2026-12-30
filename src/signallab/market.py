"""Проверенные месячные разделы Binance Spot 1h. Время архива с 2025 года — мкс."""

import argparse
import csv
import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import duckdb

from .events import LOCK_START, check_instant, check_interval
from .public import get, log, now, save

PAIRS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "TONUSDT", "ARBUSDT")
START = datetime(2025, 1, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
HOUR_US = 3_600_000_000
ARCHIVE = "https://data.binance.vision/data/spot/monthly/klines"
INFO = "https://data-api.binance.vision/api/v3/exchangeInfo?symbol="
ROOT = Path("data/market/spot-1h")


def next_month(start):
    return (start + timedelta(days=32)).replace(day=1)


def validate(start, end):
    check_interval(start, end)
    if start < START or end > LOCK_START or end > now():
        raise PermissionError("Разрешены только завершённые месяцы до июля 2026")
    if any(t != t.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
           for t in (start, end)):
        raise ValueError("Нужны границы месяцев UTC")


def number(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,18})?", value):
        raise ValueError("Неверное десятичное значение")
    return Decimal(value)


def parse_archive(blob, filename, start, end):
    validate(start, end)
    rows = {}
    base = int(start.timestamp()) * 1_000_000
    with ZipFile(BytesIO(blob)) as archive:
        if archive.namelist() != [filename] or archive.infolist()[0].file_size > 2_000_000:
            raise ValueError("Неверный состав ZIP")
        with archive.open(filename) as stream:
            for row in csv.reader(TextIOWrapper(stream, encoding="ascii")):
                if len(row) != 12:
                    raise ValueError("Ожидается 12 полей")
                opened, closed = int(row[0]), int(row[6])
                if not (base <= opened < int(end.timestamp()) * 1_000_000
                        and opened % HOUR_US == 0 and closed == opened + HOUR_US - 1):
                    raise ValueError("Неверная граница часа или единицы времени, ожидаются мкс")
                if opened in rows:
                    raise ValueError("Повтор свечи")
                o, h, low, c, volume = map(number, row[1:6])
                quote, buy_base, buy_quote = map(number, (row[7], row[9], row[10]))
                trades = int(row[8])
                if not (0 < low <= min(o, c) <= max(o, c) <= h and trades >= 0
                        and buy_base <= volume and buy_quote <= quote):
                    raise ValueError("Несогласованные цены или объёмы")
                rows[opened] = (opened, closed, o, h, low, c, volume, quote, trades, buy_base, buy_quote)
    if not rows:
        raise ValueError("Пустой архив")
    gaps = []
    for i in range((end - start) // HOUR):
        if base + i * HOUR_US not in rows:
            at = start + i * HOUR
            if gaps and gaps[-1][1] == at.isoformat():
                gaps[-1][1] = (at + HOUR).isoformat()
            else:
                gaps.append([at.isoformat(), (at + HOUR).isoformat()])
    return [rows[k] for k in sorted(rows)], gaps


def parquet(path, rows):
    tmp = path.with_suffix(".part")
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE bars (
            open_us BIGINT PRIMARY KEY, close_us BIGINT, open_price DECIMAL(38,18),
            high DECIMAL(38,18), low DECIMAL(38,18), close_price DECIMAL(38,18),
            volume DECIMAL(38,18), quote_volume DECIMAL(38,18), trades BIGINT,
            buy_base DECIMAL(38,18), buy_quote DECIMAL(38,18))""")
        db.executemany("INSERT INTO bars VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        db.table("bars").order("open_us").write_parquet(str(tmp))
    tmp.replace(path)


def month(root, symbol, start, fetch=get):
    end = next_month(start)
    validate(start, end)
    if symbol not in PAIRS:
        raise ValueError("Неизвестный инструмент")
    stem = f"{symbol}-1h-{start:%Y-%m}"
    url = f"{ARCHIVE}/{symbol}/1h/{stem}.zip"
    folder = root / symbol
    meta, data = folder / f"{stem}.json", folder / f"{stem}.parquet"
    if meta.exists():
        record = json.loads(meta.read_text())
        if record["url"] != url or sha256(data.read_bytes()).hexdigest() != record["parquet_sha256"]:
            raise ValueError("Повреждён локальный раздел. Нужна проверка владельца")
        return record
    checksum, name = fetch(url + ".CHECKSUM").decode("ascii").split()
    if name.lstrip("*") != stem + ".zip":
        raise ValueError("Чужая контрольная сумма")
    blob = fetch(url)
    observed = now()
    if sha256(blob).hexdigest() != checksum:
        raise ValueError("Ошибка SHA-256 архива")
    rows, gaps = parse_archive(blob, stem + ".csv", start, end)
    folder.mkdir(parents=True, exist_ok=True)
    parquet(data, rows)
    record = dict(url=url, archive_sha256=checksum, observed_at=observed.isoformat(),
                  parquet_sha256=sha256(data.read_bytes()).hexdigest(), rows=len(rows),
                  gaps=gaps, historical_available_at=None, time_unit="us")
    save(meta, record)
    return record


def rules(root, symbol, fetch=get):
    if symbol not in PAIRS:
        raise ValueError("Неизвестный инструмент")
    check_instant(now())
    raw = fetch(INFO + symbol)
    at = now()
    check_instant(at)
    item, = json.loads(raw)["symbols"]
    if (item["symbol"] != symbol or item["quoteAsset"] != "USDT"
            or not item["status"] or type(item["isSpotTradingAllowed"]) is not bool):
        raise ValueError("Некорректный статус инструмента")
    filters = {f["filterType"]: f for f in item["filters"]}
    for kind, field in (("PRICE_FILTER", "tickSize"), ("LOT_SIZE", "stepSize"),
                        ("LOT_SIZE", "minQty"), ("LOT_SIZE", "maxQty")):
        number(filters[kind][field])
    notional = filters.get("NOTIONAL") or filters["MIN_NOTIONAL"]
    number(notional["minNotional"])
    snapshot = dict(url=INFO + symbol, sha256=sha256(raw).hexdigest(),
                    observed_at=at.isoformat(), historical=False, instrument=item)
    save(root / "rules" / symbol / f"{at:%Y%m%dT%H%M%S%fZ}.json", snapshot)
    return item["status"]


def collect(root, start, end, *, symbols=PAIRS, fetch=get, snapshot=False):
    validate(start, end)
    if not symbols or not set(symbols) <= set(PAIRS) or len(symbols) != len(set(symbols)):
        raise ValueError("Проверьте список инструментов")
    report = {}
    journal = root / "attempts.jsonl"
    def checkpoint(complete=False):
        for stats in report.values():
            stats["coverage"] = stats["rows"] / stats["expected"]
        save(root / "coverage.json", dict(start=start.isoformat(), end=end.isoformat(),
             pairs=report, scan_complete=complete, updated_at=now().isoformat()))

    for symbol in symbols:
        report[symbol] = dict(expected=(end - start) // HOUR, rows=0, gaps=[], errors=[])
    checkpoint()
    for symbol, stats in report.items():
        current = start
        while current < end:
            try:
                record = month(root, symbol, current, fetch)
                stats["rows"] += record["rows"]
                stats["gaps"].extend(record["gaps"])
                log(journal, symbol=symbol, **record)
            except (OSError, ValueError, BadZipFile, KeyError) as exc:
                error = dict(month=current.isoformat(), reason=str(exc))
                log(journal, symbol=symbol, **error)
                stats["errors"].append(error)
                # При сетевой блокировке или лимите не повторяем запросы ко всему архиву.
                if isinstance(exc, OSError) and getattr(exc, "code", None) != 404:
                    checkpoint()
                    raise
            checkpoint()
            current = next_month(current)
        if snapshot:
            try:
                stats["current_status"] = rules(root, symbol, fetch)
            except (OSError, ValueError, KeyError) as exc:
                log(journal, symbol=symbol, source=INFO, reason=str(exc))
                stats["errors"].append(dict(source=INFO, reason=str(exc)))
                checkpoint()
                raise
    checkpoint(True)
    return report


def boundary(text):
    return datetime.strptime(text, "%Y-%m").replace(tzinfo=UTC)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=boundary, default=START)
    parser.add_argument("--end", type=boundary, default=LOCK_START, help="месяц справа исключён")
    parser.add_argument("--symbols", choices=PAIRS, nargs="+", default=PAIRS)
    parser.add_argument("--rules", action="store_true", help="сохранить текущие правила отдельно")
    args = parser.parse_args()
    try:
        report = collect(ROOT, args.start, args.end, symbols=args.symbols, snapshot=args.rules)
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit(f"Сбор прерван: {exc}. См. {ROOT}/attempts.jsonl. После устранения причины повторите команду для продолжения.") from exc
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if any(r["errors"] or r["gaps"] for r in report.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
