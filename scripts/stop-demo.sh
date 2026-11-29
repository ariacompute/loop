#!/usr/bin/env bash
# Stop the backend, frontend and container in order.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

say() { printf '\033[36m[loop]\033[0m %s\n' "$*"; }

kill_pid() {
  local file="$1"
  [ -f "$file" ] || return 0
  local pid
  pid="$(cat "$file" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    # The backend's finally: tunnel.close() waits up to 3s per tailcat child
    # (serve + forward); allow it to finish before escalating to SIGKILL.
    for _ in {1..30}; do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.3
    done
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$file"
}

kill_pid artifacts/api.pid
kill_pid artifacts/web.pid
pkill -f "python -m loop.app" 2>/dev/null || true
pkill -f "vite" 2>/dev/null || true

# Real tailcat serve/forward are separate children; SIGTERM on the Python parent
# does not run its finally: tunnel.close(), so they must be reaped explicitly.
# Match the process name, not a command-line substring, to avoid killing the
# caller's own shell when it happens to mention bin/tailcat in its arguments.
pkill -x tailcat 2>/dev/null || true
for _ in {1..10}; do
  pgrep -x tailcat >/dev/null 2>&1 || break
  sleep 0.3
done
pkill -9 -x tailcat 2>/dev/null || true

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  docker compose down >/dev/null 2>&1 || true
fi

say "Stopped"
