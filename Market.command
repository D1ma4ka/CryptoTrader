#!/bin/bash
set -eu
cd "$(dirname "$0")"
./SignalLab.command --check
echo "Binance Spot · 5 пар · январь 2025 — июнь 2026 включительно"
exec .venv-signallab/bin/python -m signallab.market
