#!/usr/bin/env sh
# One-click web demo for macOS and Linux: ./start_demo.sh [--model PATH] [--port N]
# First run creates .venv and installs the package; later runs reinstall only when
# pyproject.toml changes.
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || { echo "python3 (3.10+) not found"; exit 1; }
if [ ! -x .venv/bin/python ]; then
  echo "[1/3] Creating the virtual environment .venv ..."
  "$PY" -m venv .venv
fi
if ! cmp -s pyproject.toml .venv/installed-pyproject.toml; then
  echo "[2/3] Installing the package and its web dependencies ..."
  .venv/bin/python -m pip install --disable-pip-version-check -q -e ".[serve]"
  cp pyproject.toml .venv/installed-pyproject.toml
else
  echo "[2/3] Dependencies already installed."
fi
echo "[3/3] Starting the demo (Ctrl+C to stop) ..."
exec .venv/bin/python scripts/demo.py "$@"
