#!/usr/bin/env bash
# Run frontend checks: lint, type check, tests, build.
set -euo pipefail

cd "$(dirname "$0")/../frontend"

if [ ! -d node_modules ]; then
  echo "Installing frontend dependencies..."
  npm install
fi

echo "==> eslint"
npm run lint
echo "==> tsc"
npm run typecheck
echo "==> vitest"
npm test
echo "==> next build"
npm run build
echo "All frontend checks passed."
