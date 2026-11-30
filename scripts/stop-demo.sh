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

# Real tailcat serve/forward are separate children; SIGTERM on the Python parent
# does not run its finally: tunnel.close(), so they must be reaped explicitly.
# Only PIDs belonging to this stack are eligible: a global `pkill -x tailcat`
# would also kill unrelated clients on a shared dev machine or CI runner.
tailcat_descendants() {
  local parent="$1" child cmd
  [ -n "$parent" ] || return 0
  while read -r child; do
    [ -n "$child" ] || continue
    cmd="$(ps -p "$child" -o args= 2>/dev/null || true)"
    case "$cmd" in
      *tailcat*) printf '%s\n' "$child" ;;
    esac
    tailcat_descendants "$child"
  done < <(pgrep -P "$parent" 2>/dev/null || true)
}

# Capture descendants before kill_pid removes the API pid file. This fallback
# covers stacks started without the PID file; the file itself is authoritative.
FALLBACK_PIDS=""
if [ -f artifacts/api.pid ]; then
  API_PID="$(cat artifacts/api.pid 2>/dev/null || true)"
  FALLBACK_PIDS="$(tailcat_descendants "$API_PID")"
fi

kill_pid artifacts/api.pid
kill_pid artifacts/web.pid
pkill -f "python -m loop.app" 2>/dev/null || true
pkill -f "vite" 2>/dev/null || true

PID_FILE="artifacts/tailcat.pid"
TAILCAT_PIDS=""
if [ -f "$PID_FILE" ]; then
  TAILCAT_PIDS="$(cat "$PID_FILE" 2>/dev/null || true)"
fi
if [ -n "$TAILCAT_PIDS" ] && [ -n "$FALLBACK_PIDS" ]; then
  TAILCAT_PIDS="$TAILCAT_PIDS
$FALLBACK_PIDS"
elif [ -n "$FALLBACK_PIDS" ]; then
  TAILCAT_PIDS="$FALLBACK_PIDS"
fi

# Verify the command line before signalling: a recycled PID must not turn this
# into a kill of an unrelated process. Zombies are already inert.
PIDS=""
for pid in $TAILCAT_PIDS; do
  case "$pid" in ''|*[!0-9]*) continue ;; esac
  cmd="$(ps -p "$pid" -o args= 2>/dev/null || true)"
  state="$(ps -p "$pid" -o stat= 2>/dev/null || true)"
  case "$cmd" in
    *tailcat*) ;;
    *) continue ;;
  esac
  case "$state" in
    *Z*) continue ;;
  esac
  PIDS="$PIDS $pid"
done
if [ -n "$PIDS" ]; then
  # shellcheck disable=SC2086
  kill $PIDS 2>/dev/null || true
  alive=""
  for _ in {1..10}; do
    alive=""
    for pid in $PIDS; do
      if kill -0 "$pid" 2>/dev/null; then alive="$alive $pid"; fi
    done
    [ -z "$alive" ] && break
    sleep 0.3
  done
  if [ -n "$alive" ]; then
    # Re-check the command line before escalating, in case the PID was reused.
    doomed=""
    for pid in $alive; do
      cmd="$(ps -p "$pid" -o args= 2>/dev/null || true)"
      case "$cmd" in *tailcat*) doomed="$doomed $pid" ;; esac
    done
    if [ -n "$doomed" ]; then
      # shellcheck disable=SC2086
      kill -9 $doomed 2>/dev/null || true
    fi
  fi
fi
rm -f "$PID_FILE"

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  docker compose down >/dev/null 2>&1 || true
fi

say "Stopped"
