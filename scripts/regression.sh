#!/usr/bin/env bash
# Run the regression cases against the running app, from my machine (spec 017).
# Usage: scripts/regression.sh [case names] [--list]
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
exec .venv/bin/python evals/regression.py "$@"
