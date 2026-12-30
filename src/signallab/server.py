"""Локальный API только для чтения. Запуск из корня проекта."""

import json
import mimetypes
import re
import sqlite3
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .baselines import compare
from .dashboard import section
from .events import check_instant
from .market import ROOT as MARKET, validate
from .model import experiment
from .paper import ROOT as PAPER
from .public import now
from .split_demo import encode

WEB = Path("web/dist")


def history(root=MARKET):
    file = root / "coverage.json"
    if not file.exists():
        return dict(dataset="history", message="Нет отчёта покрытия. Загрузите разрешённые месяцы через signallab.market.")
    report = json.loads(file.read_text())
    validate(datetime.fromisoformat(report["start"]), datetime.fromisoformat(report["end"]))
    if report.get("scan_complete") is False:
        return dict(dataset="history", report=report, message="Сбор не завершён. Покрытие предварительное. Проверьте attempts.jsonl.")
    return dict(dataset="history", report=report,
                message="Покрытие архива. Историческая доступность цен и правила торговли не подтверждены.")


def paper(root=PAPER):
    check_instant(now())
    file = root / "stream.sqlite"
    message = "Поток на паузе" if (root / "PAUSED").exists() else "Нет наблюдений публичного потока."
    rows = []
    if file.exists():
        db = sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='ticks'").fetchone():
                for (raw,) in db.execute("SELECT result FROM ticks ORDER BY rowid DESC LIMIT 100"):
                    record = json.loads(raw)
                    check_instant(datetime.fromisoformat(record["at"]))
                    rows.append(record)
        finally:
            db.close()
    if rows and not (root / "PAUSED").exists():
        age = now() - datetime.fromisoformat(rows[0]["id"])
        message = "Последний снимок устарел" if age.total_seconds() > 5 else "Последняя запись BTCUSDT"
    return dict(dataset="paper", message=message, rows=rows)


class Handler(BaseHTTPRequestHandler):
    def send(self, body, mime="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        port = self.server.server_port
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return self.send(b"{}", status=403)
        path = urlsplit(self.path).path
        matched = re.fullmatch(r"/api/demo/(trend|passive|hold|cash|ridge)/(2026-0[1-6])", path)
        try:
            if matched:
                data = section(self.server.report, *matched.groups())
            elif path == "/api/history":
                data = history()
            elif path == "/api/paper":
                data = paper()
            elif path == "/" or re.fullmatch(r"/assets/[\w.-]+\.(js|css|woff2)", path):
                file = WEB / ("index.html" if path == "/" else path[1:])
                if file.is_file() and WEB.resolve() in file.resolve().parents:
                    return self.send(file.read_bytes(), mimetypes.guess_type(file)[0])
                return self.send(b"{}", status=404)
            else:
                return self.send(b"{}", status=404)
            self.send(encode(data).encode())
        except (ValueError, KeyError, OSError, sqlite3.Error):
            self.send(b'{"error":"unavailable"}', status=503)


def create_server(port=8765):
    report = compare()
    model = experiment()
    report["runs"]["ridge"] = model["run"]
    predictions = {(p["at"], p["pair"]): p | {"fit_at": fold["fit_at"]}
                   for fold in model["folds"] for p in fold["predictions"]}
    for row in model["run"]["trace"]:
        for decision in row["decisions"]:
            decision["forecast"] = predictions[row["at"], decision["pair"]]
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.report = report
    return server


if __name__ == "__main__":
    if not (WEB / "index.html").exists():
        raise SystemExit("Сначала выполните npm run build в web")
    with create_server() as server:
        print("SignalLab · http://127.0.0.1:8765", flush=True)
        server.serve_forever()
