#!/bin/bash
set -eu
cd "$(dirname "$0")"
if ! command -v python3.12 >/dev/null; then
    echo "Требуется Python 3.12. Установите его с python.org и запустите снова."
    exit 1
fi
if [ ! -x .venv-signallab/bin/python ]; then
    python3.12 -m venv .venv-signallab
fi
python=.venv-signallab/bin/python
if [ ! -f .venv-signallab/installed ] || [ pyproject.toml -nt .venv-signallab/installed ]; then
    "$python" -m pip install -e .
    touch .venv-signallab/installed
fi
if [ ! -f web/dist/index.html ]; then
    if ! command -v npm >/dev/null; then
        echo "Для сборки из Git нужны Node.js 22.12+ и npm. В готовом архиве интерфейс собран."
        exit 1
    fi
    (cd web && npm ci --no-fund --no-audit && npm run build)
fi
"$python" scripts/maintenance.py doctor
if [ "${1:-}" = "--check" ]; then exit 0; fi
echo "Сервер доступен только на этом компьютере. Остановка — Control+C."
exec "$python" scripts/launch.py "$@"
