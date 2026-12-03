#!/usr/bin/env bash
# Save the whole TastyAI database to one file in backups/.
# It has the recipes with their embeddings, load_state, and the Flyway history,
# so a restore does not need to pay for the embeddings again.
# Usage: scripts/backup-db.sh
set -euo pipefail
cd "$(dirname "$0")/.."

mkdir -p backups
file="backups/tastyai-$(date +%Y-%m-%d-%H%M).dump"
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$file.partial"
mv "$file.partial" "$file"
echo "Saved $file ($(du -h "$file" | cut -f1))"
