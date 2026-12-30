"""Открывать только тот сервер, который удалось привязать к локальному порту."""

import sys
import webbrowser
from threading import Thread

from signallab.server import create_server

try:
    server = create_server()
except OSError as exc:
    raise SystemExit(f"Не удалось занять порт 8765. Закройте предыдущий запуск SignalLab. {exc}") from exc

with server:
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"Панель SignalLab · {url}", flush=True)
    if sys.platform == "darwin" and "--no-browser" not in sys.argv:
        Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Панель остановлена")
