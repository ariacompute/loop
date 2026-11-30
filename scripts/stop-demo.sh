#!/usr/bin/env bash
# Stop the backend, frontend and container in order.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

say() { printf '\033[36m[loop]\033[0m %s\n' "$*"; }

# config.py loads .env via dotenv, but shell scripts do not. Resolve the same
# variable here so `make up` and `make down` agree even when only .env sets it.
# Only this non-secret key is parsed; other .env values are never printed.
resolve_pid_file() {
  if [ -n "${LOOP_TAILCAT_PID_FILE:-}" ]; then
    printf '%s' "$LOOP_TAILCAT_PID_FILE"
    return
  fi
  if [ -f .env ]; then
    local from_env
    from_env="$(sed -n \
      -e 's/^[[:space:]]*LOOP_TAILCAT_PID_FILE[[:space:]]*=[[:space:]]*//p' \
      -e 's/^[[:space:]]*export[[:space:]][[:space:]]*LOOP_TAILCAT_PID_FILE[[:space:]]*=[[:space:]]*//p' \
      .env | tail -n 1 || true)"
    from_env="${from_env%\"}"; from_env="${from_env#\"}"
    from_env="${from_env%\'}"; from_env="${from_env#\'}"
    if [ -n "$from_env" ]; then printf '%s' "$from_env"; return; fi
  fi
  printf '%s' "artifacts/tailcat.pid"
}
PID_FILE="$(resolve_pid_file)"
STACK_ID_FILE="$ROOT/artifacts/stack.id"

# `make up` exports this marker to every backend/frontend process it starts.
# Reap only processes carrying the exact marker; never match by process name.
stack_marker() {
  [ -f "$STACK_ID_FILE" ] || return 0
  local marker
  marker="$(cat "$STACK_ID_FILE" 2>/dev/null || true)"
  case "$marker" in
    ''|*[!A-Za-z0-9._-]*) return 0 ;;
  esac
  printf '%s' "$marker"
}

stack_processes() {
  local marker="$1" proc pid state
  [ -n "$marker" ] || return 0
  for proc in /proc/[0-9]*; do
    [ -r "$proc/environ" ] || continue
    pid="${proc##*/}"
    [ "$pid" = "$$" ] && continue
    if ! { tr '\0' '\n' < "$proc/environ"; } 2>/dev/null | grep -Fxq "LOOP_STACK_ID=$marker"; then
      continue
    fi
    state="$(ps -p "$pid" -o stat= 2>/dev/null || true)"
    case "$state" in
      ''|*Z*) continue ;;
    esac
    printf '%s\n' "$pid"
  done
}

terminate_stack() {
  local marker="$1" pids alive verified doomed pid state
  [ -n "$marker" ] || return 0
  pids="$(stack_processes "$marker")"
  [ -n "$pids" ] || return 0
  say "Stopping this stack's backend and frontend"
  # shellcheck disable=SC2086
  kill $pids 2>/dev/null || true
  for _ in {1..30}; do
    alive=""
    for pid in $pids; do
      state="$(ps -p "$pid" -o stat= 2>/dev/null || true)"
      case "$state" in ''|*Z*) continue ;; esac
      if kill -0 "$pid" 2>/dev/null; then alive="$alive $pid"; fi
    done
    [ -z "$alive" ] && break
    sleep 0.3
  done
  if [ -n "$alive" ]; then
    verified="$(stack_processes "$marker")"
    doomed=""
    for pid in $alive; do
      case " $verified " in *" $pid "*) doomed="$doomed $pid" ;; esac
    done
    if [ -n "$doomed" ]; then
      # shellcheck disable=SC2086
      kill -9 $doomed 2>/dev/null || true
    fi
  fi
}

# Kernel starttime (field 22) is stable for a process lifetime and changes on
# PID reuse. The tunnel writes it next to the PID; an absent stat means a
# non-Linux host or a legacy pid-only file.
start_token() {
  local pid="$1" stat rest
  [ -r "/proc/$pid/stat" ] || return 0
  stat="$(cat "/proc/$pid/stat" 2>/dev/null || true)"
  rest="${stat##*) }"
  [ "$rest" != "$stat" ] || return 0
  # After comm, field 3 is state; starttime (field 22) is token 20.
  printf '%s' "$(printf '%s' "$rest" | awk '{print $20}')"
}

exe_path() {
  readlink "/proc/$1/exe" 2>/dev/null || true
}

tailcat_binary_realpath() {
  local bin="${LOOP_TAILCAT_BIN:-./bin/tailcat}"
  if [ ! -e "$bin" ]; then
    bin="$(command -v tailcat 2>/dev/null || true)"
  fi
  [ -n "$bin" ] || return 0
  realpath "$bin" 2>/dev/null || printf '%s' "$bin"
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

# Capture descendants before the marked stack is stopped. This fallback covers
# stacks started without the marker; the marker itself is authoritative.
FALLBACK_PIDS=""
if [ -f artifacts/api.pid ]; then
  API_ENTRY="$(cat artifacts/api.pid 2>/dev/null || true)"
  API_PID="${API_ENTRY%%:*}"
  FALLBACK_PIDS="$(tailcat_descendants "$API_PID")"
fi

STACK_MARKER="$(stack_marker)"
terminate_stack "$STACK_MARKER"
rm -f artifacts/api.pid artifacts/web.pid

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

# Verify identity before signalling: a recycled PID or a stale pid-only file
# must not turn this into a kill of an unrelated process. Zombies are inert.
declare -A TOKENS=()
FALLBACK_FLAT="$(printf '%s' "$FALLBACK_PIDS" | tr '\n' ' ')"
TC_REAL="$(tailcat_binary_realpath)"
PIDS=""
for entry in $TAILCAT_PIDS; do
  pid="${entry%%:*}"
  token=""
  [ "$entry" = "$pid" ] || token="${entry#*:}"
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
  if [ -n "$token" ]; then
    [ "$(start_token "$pid")" = "$token" ] || continue
  else
    # Legacy format: require the exact binary or a captured child of this
    # stack's API process; a foreign process merely named tailcat is not enough.
    case " $FALLBACK_FLAT " in
      *" $pid "*) ;;
      *)
        [ -n "$TC_REAL" ] && [ "$(exe_path "$pid")" = "$TC_REAL" ] || continue
        ;;
    esac
  fi
  TOKENS[$pid]="$token"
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
    # Re-check identity before escalating, in case the PID was reused meanwhile.
    doomed=""
    for pid in $alive; do
      cmd="$(ps -p "$pid" -o args= 2>/dev/null || true)"
      case "$cmd" in *tailcat*) ;; *) continue ;; esac
      token="${TOKENS[$pid]:-}"
      if [ -n "$token" ]; then
        [ "$(start_token "$pid")" = "$token" ] || continue
      elif [ -z "$TC_REAL" ] || [ "$(exe_path "$pid")" != "$TC_REAL" ]; then
        case " $FALLBACK_FLAT " in *" $pid "*) ;; *) continue ;; esac
      fi
      doomed="$doomed $pid"
    done
    if [ -n "$doomed" ]; then
      # shellcheck disable=SC2086
      kill -9 $doomed 2>/dev/null || true
    fi
  fi
fi
rm -f "$PID_FILE" "$STACK_ID_FILE"

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  docker compose down >/dev/null 2>&1 || true
fi

say "Stopped"
