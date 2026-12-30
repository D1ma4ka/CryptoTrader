import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import duckdb
import pytest

from signallab.market import (
    HOUR_US, LOCK_START, PAIRS, START, collect, month, next_month, rules,
)

BASE = int(START.timestamp()) * 1_000_000


def bar(at):
    return f"{at},10,12,9,11,1.25,{at + HOUR_US - 1},13,2,1,11,0\n"


def archive(rows, calls):
    def fetch(url):
        calls.append(url)
        filename = Path(url.removesuffix(".CHECKSUM")).name
        output = BytesIO()
        with ZipFile(output, "w") as zipfile:
            zipfile.writestr(filename.replace(".zip", ".csv"), rows)
        blob = output.getvalue()
        if url.endswith(".CHECKSUM"):
            return f"{sha256(blob).hexdigest()}  {filename}".encode()
        return blob
    return fetch


def test_resume_coverage_and_parquet(tmp_path):
    calls = []
    fetch = archive(bar(BASE + 2 * HOUR_US) + bar(BASE), calls)
    result = collect(tmp_path, START, next_month(START), fetch=fetch)
    assert set(result) == set(PAIRS)
    for symbol in PAIRS:
        stats = result[symbol]
        assert stats["rows"] == 2 and stats["coverage"] == 2 / 744
        assert stats["gaps"][0] == ["2025-01-01T01:00:00+00:00", "2025-01-01T02:00:00+00:00"]
        data, = (tmp_path / symbol).glob("*.parquet")
        with duckdb.connect() as db:
            rows = db.read_parquet(str(data)).fetchall()
        assert [row[0] for row in rows] == [BASE, BASE + 2 * HOUR_US]
        assert rows[0][5] == 11 and rows[0][6] == 1.25
    assert collect(tmp_path, START, next_month(START), fetch=fetch) == result
    assert len(calls) == 10
    data.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Повреждён"):
        month(tmp_path, symbol, START, fetch)


def test_interrupted_download(tmp_path):
    calls = []
    fetch = archive(bar(BASE), calls)
    def interrupted(url):
        if "ETHUSDT" in url:
            raise OSError("offline")
        return fetch(url)
    with pytest.raises(OSError):
        collect(tmp_path, START, next_month(START), fetch=interrupted)
    assert "offline" in (tmp_path / "attempts.jsonl").read_text()
    collect(tmp_path, START, next_month(START), fetch=fetch)
    assert len(calls) == 10


@pytest.mark.parametrize("rows", [
    bar(BASE // 1000), bar(BASE) * 2, bar(BASE + 1), bar(BASE).replace("12,", "8,"),
    bar(BASE).replace("1.25", "NaN"), bar(BASE).replace(str(BASE + HOUR_US - 1), str(BASE)),
])
def test_bad_partition(tmp_path, rows):
    with pytest.raises(ValueError):
        month(tmp_path, PAIRS[0], START, archive(rows, []))
    assert not list(tmp_path.rglob("*.parquet"))


def test_checksum_and_lock(tmp_path):
    def corrupt(url):
        return b"fake BTCUSDT-1h-2025-01.zip" if url.endswith("CHECKSUM") else b"123"
    with pytest.raises(ValueError, match="SHA-256"):
        month(tmp_path, PAIRS[0], START, corrupt)
    with pytest.raises(PermissionError):
        collect(tmp_path, START, next_month(LOCK_START), fetch=lambda _: pytest.fail())
    assert not list(tmp_path.iterdir())


def test_status_snapshot_only(tmp_path):
    info = dict(symbol=PAIRS[0], status="HALT", quoteAsset="USDT", isSpotTradingAllowed=False,
                filters=[dict(filterType="PRICE_FILTER", tickSize="0.01"),
                         dict(filterType="LOT_SIZE", minQty="1", maxQty="20", stepSize="1"),
                         dict(filterType="NOTIONAL", minNotional="10")])
    raw = json.dumps({"symbols": [info]}).encode()
    assert rules(tmp_path, PAIRS[0], lambda _: raw) == "HALT"
    file, = tmp_path.rglob("*.json")
    assert json.loads(file.read_text())["historical"] is False
    with pytest.raises(ValueError):
        rules(tmp_path, PAIRS[1], lambda _: raw)


def test_interrupted_scan_replaces_old_coverage(tmp_path):
    from signallab.server import history

    def blocked(url):
        raise OSError("403")

    collect(tmp_path, START, next_month(START), symbols=PAIRS[:1], fetch=archive(bar(BASE), []))
    with pytest.raises(OSError):
        collect(tmp_path, START, LOCK_START, fetch=blocked)
    response = history(tmp_path)
    assert "не завершён" in response["message"]
    report = response["report"]
    assert report["scan_complete"] is False
    assert set(report["pairs"]) == set(PAIRS)
    assert report["pairs"]["BTCUSDT"]["rows"] == 1
    assert report["pairs"]["BTCUSDT"]["errors"][0]["reason"] == "403"
