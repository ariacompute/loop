#!/usr/bin/env bash
# Start the backend (API + MCP + tunnel), the front-end and Keycloak (optional).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p artifacts .playwright-cli

API_PORT="${LOOP_API_PORT:-8000}"
WEB_PORT="${LOOP_WEB_PORT:-5173}"
MCP_PORT="${LOOP_MCP_PORT:-9100}"
TC_PORT="${LOOP_TC_PORT:-9200}"
AUTH_MODE="${LOOP_AUTH_MODE:-keycloak}"
WEB_READY_ATTEMPTS="${LOOP_WEB_READY_ATTEMPTS:-40}"
KC_READY_ATTEMPTS="${LOOP_KC_READY_ATTEMPTS:-120}"

say() { printf '\033[36m[loop]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[loop]\033[0m %s\n' "$*" >&2; }
fail() {
  warn "$*"
  exit 1
}

case "$WEB_READY_ATTEMPTS" in
  ''|*[!0-9]*) fail "LOOP_WEB_READY_ATTEMPTS must be a positive integer" ;;
esac
[ "$WEB_READY_ATTEMPTS" -gt 0 ] || fail "LOOP_WEB_READY_ATTEMPTS must be a positive integer"
case "$KC_READY_ATTEMPTS" in
  ''|*[!0-9]*) fail "LOOP_KC_READY_ATTEMPTS must be a positive integer" ;;
esac
[ "$KC_READY_ATTEMPTS" -gt 0 ] || fail "LOOP_KC_READY_ATTEMPTS must be a positive integer"

if curl -fsS "http://127.0.0.1:$API_PORT/healthz" >/dev/null 2>&1; then
  fail "A Loop backend is already running on port $API_PORT: run make down first"
fi
if curl -fsS "http://127.0.0.1:$WEB_PORT/" >/dev/null 2>&1; then
  fail "Port $WEB_PORT is occupied: run make down first, or set LOOP_WEB_PORT=5174 and retry"
fi

if [ ! -x "${LOOP_TAILCAT_BIN:-./bin/tailcat}" ] && ! command -v tailcat >/dev/null 2>&1; then
  if [ "${LOOP_ALLOW_INSECURE_TUNNEL:-0}" = "1" ]; then
    warn "tailcat not found: falling back to the insecure loopback proxy (no WireGuard E2E, local demo only)"
  else
    fail "tailcat not found: install a pinned binary, or export LOOP_ALLOW_INSECURE_TUNNEL=1 for a local demo (e2e_encrypted=false)"
  fi
fi

# Mark every process started by this stack so `make down` can reap the whole
# tree (uv/python, npm/vite) without matching same-named processes on the host.
STACK_ID="loop-$$-$(date +%s)-$RANDOM"
printf '%s\n' "$STACK_ID" > "$ROOT/artifacts/stack.id"
export LOOP_STACK_ID="$STACK_ID"

if command -v docker >/dev/null 2>&1; then
  if [ "$AUTH_MODE" = "keycloak" ]; then
    say "Starting Keycloak (pinned tag 26.0, waiting for health check)"
    docker compose up -d keycloak
    say "Waiting for Keycloak realm (up to $((KC_READY_ATTEMPTS * 2))s, LOOP_KC_READY_ATTEMPTS=$KC_READY_ATTEMPTS)"
    for _ in $(seq 1 "$KC_READY_ATTEMPTS"); do
      if curl -fsS "http://127.0.0.1:8081/realms/loop" >/dev/null 2>&1; then break; fi
      sleep 2
    done
    if curl -fsS "http://127.0.0.1:8081/realms/loop" >/dev/null 2>&1; then
      TEST_USER="${LOOP_KC_TEST_USER:-alice}"
      TEST_PASS="${LOOP_KC_TEST_PASSWORD:-$(openssl rand -hex 8)}"
      # Only the gitignored artifact carries the password; never print it.
      printf 'LOOP_KC_TEST_USER=%s\nLOOP_KC_TEST_PASSWORD=%s\n' "$TEST_USER" "$TEST_PASS" \
        > artifacts/keycloak-e2e.env
      chmod 600 artifacts/keycloak-e2e.env
      docker compose exec -T \
        -e "KC_ADMIN_USER=${LOOP_KC_ADMIN_USER:-admin}" \
        -e "KC_ADMIN_PASSWORD=${LOOP_KC_ADMIN_PASSWORD:-loop-admin-dev-only}" \
        -e "KC_TEST_USER=$TEST_USER" -e "KC_CLI_PASSWORD=$TEST_PASS" \
        keycloak bash -c \
          'KC=/opt/keycloak/bin/kcadm.sh; $KC config credentials --server http://localhost:8081 --realm master --user "$KC_ADMIN_USER" --password "$KC_ADMIN_PASSWORD" >/dev/null 2>&1 && KC_CLI_PASSWORD="$KC_CLI_PASSWORD" $KC set-password -r loop --username "$KC_TEST_USER" >/dev/null 2>&1' \
        || warn "Could not reset the Keycloak test user password; automation may not be able to log in"
      say "Keycloak ready: http://127.0.0.1:8081 (test user $TEST_USER; password in artifacts/keycloak-e2e.env)"
    else
      warn "Keycloak failed to start within $((KC_READY_ATTEMPTS * 2))s: falling back to dev auth mode"
      warn "Raise LOOP_KC_READY_ATTEMPTS (currently $KC_READY_ATTEMPTS) on slow hosts (WSL2 cold start can need 2-3 min)"
      export LOOP_AUTH_MODE=dev
      rm -f artifacts/keycloak-e2e.env
    fi
  fi
else
  warn "Docker unavailable: falling back to dev auth mode"
  export LOOP_AUTH_MODE=dev
fi
AUTH_MODE="${LOOP_AUTH_MODE:-$AUTH_MODE}"

# A pinned bootstrapped tailcat publishes its client nodekey here; use it as the
# single peer identity shared by mcp.guard and tailcat serve --allow.
if [ -z "${LOOP_AGENT_PEER_KEY:-}" ] && [ -s keys/client-default.public ]; then
  LOOP_AGENT_PEER_KEY="$(head -n 1 keys/client-default.public)"
  export LOOP_AGENT_PEER_KEY
fi

say "Starting backend (API $API_PORT / MCP $MCP_PORT / tunnel $TC_PORT)"
( cd "$ROOT" && LOOP_API_PORT="$API_PORT" LOOP_MCP_PORT="$MCP_PORT" LOOP_TC_PORT="$TC_PORT" \
  LOOP_WEB_PORT="$WEB_PORT" LOOP_AUTH_MODE="$AUTH_MODE" \
  uv run python -m loop.app ) > "$ROOT/artifacts/api.log" 2>&1 &
echo $! > "$ROOT/artifacts/api.pid"

say "Starting front-end ($WEB_PORT)"
( cd "$ROOT/web" && npm run dev -- --port "$WEB_PORT" --host 127.0.0.1 ) > "$ROOT/artifacts/web.log" 2>&1 &
echo $! > "$ROOT/artifacts/web.pid"

say "Waiting for backend health check…"
for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:$API_PORT/healthz" >/dev/null 2>&1; then break; fi
  sleep 0.5
done
curl -fsS "http://127.0.0.1:$API_PORT/healthz" >/dev/null 2>&1 || fail "Backend did not become ready; see artifacts/api.log"

# E2E and screenshots both probe the console before driving a browser. Wait for
# Vite here so a slow frontend cannot turn into a SKIP (or a strict-mode failure).
say "Waiting for console on $WEB_PORT…"
console_ready() {
  local body
  body="$(curl -fsS "http://127.0.0.1:$WEB_PORT/" 2>/dev/null || true)"
  case "$body" in
    *"Loop Security Agent Console"*) return 0 ;;
    *) return 1 ;;
  esac
}
for _ in $(seq 1 "$WEB_READY_ATTEMPTS"); do
  if console_ready; then break; fi
  sleep 0.5
done
console_ready || fail "Frontend did not become ready after $WEB_READY_ATTEMPTS attempts; see artifacts/web.log"

say "Console:  http://127.0.0.1:$WEB_PORT"
say "API:     http://127.0.0.1:$API_PORT"
say "Auth mode: ${AUTH_MODE}"
if [ "${LOOP_ALLOW_INSECURE_TUNNEL:-0}" = "1" ]; then
  warn "Tunnel is the insecure loopback proxy (e2e_encrypted=false)"
fi
say "Stop: make down"
