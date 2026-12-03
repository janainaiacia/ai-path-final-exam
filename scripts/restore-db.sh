#!/usr/bin/env bash
# Put a backup from backups/ back into the Docker database.
# It replaces what is in the database now. Run it before `docker compose up`,
# so the loader finds the recipes and does not load them again.
# Usage: scripts/restore-db.sh backups/tastyai-<date>.dump
set -euo pipefail
cd "$(dirname "$0")/.."

file="${1:?Usage: scripts/restore-db.sh backups/tastyai-<date>.dump}"
docker compose up -d postgres
until docker compose exec -T postgres pg_isready -q; do sleep 2; done
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < "$file"
echo "Restored $file. Now run: docker compose up"
