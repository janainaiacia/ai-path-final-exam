#!/usr/bin/env bash
# Run one search against the Docker database, from my machine.
# Usage: scripts/search.sh "quick Italian chicken" --avoid mushrooms --count 3
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
export DATABASE_URL="postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@localhost:${POSTGRES_HOST_PORT:-5433}/${POSTGRES_DB}"
exec .venv/bin/python -m common.search "$@"
