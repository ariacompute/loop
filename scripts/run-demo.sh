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

say() { printf '\033[36m[loop]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[loop]\033[0m %s\n' "$*" >&2; }
fail() {
  warn "$*"
  exit 1
}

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

if command -v docker >/dev/null 2>&1; then
  if [ "$AUTH_MODE" = "keycloak" ]; then
    say "Starting Keycloak (pinned tag 26.0, waiting for health check)"
    docker compose up -d keycloak
    for _ in $(seq 1 30); do
      if curl -fsS "http://127.0.0.1:8081/realms/loop" >/dev/null 2>&1; then break; fi
      sleep 2
    done
    if curl -fsS "http://127.0.0.1:8081/realms/loop" >/dev/null 2>&1; then
      TEST_PASS="$(openssl rand -hex 8)"
      docker compose exec -T keycloak bash -c \
        "export KEYCLOAK_ADMIN=\$KEYCLOAK_ADMIN KEYCLOAK_ADMIN_PASSWORD=\$KEYCLOAK_ADMIN_PASSWORD; /opt/keycloak/bin/kcadm.sh config credentials --server http://localhost:8080 --realm master --user \$KEYCLOAK_ADMIN --password \$KEYCLOAK_ADMIN_PASSWORD >/dev/null 2>&1; /opt/keycloak/bin/kcadm.sh update users/\$TEST_USER/reset-password -r loop -s type=password -s value=$TEST_PASS -s temporary=true >/dev/null 2>&1" || true
      say "Keycloak ready: http://127.0.0.1:8081 (test user alice / $TEST_PASS, local demo only)"
    else
      warn "Keycloak failed to start: falling back to dev auth mode"
      export LOOP_AUTH_MODE=dev
    fi
  fi
else
  warn "Docker unavailable: falling back to dev auth mode"
  export LOOP_AUTH_MODE=dev
fi
AUTH_MODE="${LOOP_AUTH_MODE:-$AUTH_MODE}"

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

say "Console:  http://127.0.0.1:$WEB_PORT"
say "API:     http://127.0.0.1:$API_PORT"
say "Auth mode: ${AUTH_MODE}"
if [ "${LOOP_ALLOW_INSECURE_TUNNEL:-0}" = "1" ]; then
  warn "Tunnel is the insecure loopback proxy (e2e_encrypted=false)"
fi
say "Stop: make down"
