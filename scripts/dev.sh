#!/usr/bin/env bash
# Run the full local development stack (docker compose).
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "Creating .env from .env.example..."
  cp .env.example .env
fi

docker compose up --build "$@"
