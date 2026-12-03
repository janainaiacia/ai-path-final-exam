#!/usr/bin/env bash
# Start all of TastyAI and keep it open in this terminal: Postgres, Flyway, the loader,
# the MCP server, the chat API, and the screens. It starts Docker Desktop when it is not
# running, rebuilds what changed, waits until the app answers, and then shows the live logs.
# Press Ctrl+C to stop everything.
# Usage: scripts/up.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "No .env file. Copy .env.example to .env and add your OpenRouter key." >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Starting Docker Desktop..."
  open -a Docker
  for _ in $(seq 1 60); do
    docker info >/dev/null 2>&1 && break
    sleep 2
  done
  docker info >/dev/null 2>&1 || { echo "Docker did not start. Open Docker Desktop and try again." >&2; exit 1; }
fi

logs_pid=""
stop() {
  trap - INT TERM
  echo
  echo "Stopping TastyAI..."
  [ -n "$logs_pid" ] && kill "$logs_pid" 2>/dev/null || true
  docker compose stop
  echo "Stopped. The data stays in the database volume."
  exit 0
}
trap stop INT TERM

# The loader skips the recipes that are already stored, so starting again does not pay twice.
docker compose up -d --build

port=$(grep -E '^REACT_HOST_PORT=' .env | cut -d= -f2 || true)
url="http://localhost:${port:-3000}"
echo "Waiting for the screens and the API..."
for _ in $(seq 1 60); do
  curl -sf "$url/api/sessions" >/dev/null && break
  sleep 3
done
if ! curl -sf "$url/api/sessions" >/dev/null; then
  echo "The API did not answer. Showing its last lines:" >&2
  docker compose logs --tail 30 api >&2
  stop
fi

echo
echo "TastyAI is ready: $url"
echo "Live logs below. Press Ctrl+C to stop everything."
echo

# The logs run in the background so Ctrl+C reaches the trap above and stops the containers.
docker compose logs -f --since 1s api mcp react &
logs_pid=$!
wait "$logs_pid" || true
stop
