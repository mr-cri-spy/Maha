#!/usr/bin/env bash
# Run backend checks: lint, type check, tests.
set -euo pipefail

cd "$(dirname "$0")/../backend"

if [ ! -d .venv ]; then
  echo "Creating backend virtualenv..."
  /usr/bin/python3 -m venv .venv
  .venv/bin/pip install -q -e ".[dev]"
fi

echo "==> ruff"
.venv/bin/ruff check .
.venv/bin/ruff check --config pyproject.toml ../workers
echo "==> mypy"
.venv/bin/mypy config app
MYPYPATH=. .venv/bin/mypy --config-file pyproject.toml ../workers
echo "==> pytest"
.venv/bin/pytest
echo "All backend checks passed."
