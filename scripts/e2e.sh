#!/usr/bin/env bash
# Browser end-to-end verification: consent auth -> status/capability shell -> streamed render ->
# audit dialog -> presets -> capability denial -> platform API assertions (cards.merged, gate
# decision fail-closed, anonymous rejection, plugin unload) -> harness self-optimization (offline
# run, version promotion and redacted audit trail) -> two-gate state -> scope-denied
# (SCOPE_DENIED) -> recover -> peer-removed (PEER_NOT_ALLOWED) -> audit matrix -> revocation
# -> lost authorization. An optional human-gate approval runs when the sample plugin pack is
# installed, and an optional ops-screen smoke runs when LOOP_E2E_SCREEN_URL is reachable.
#
# Requires playwright-cli and a usable Chromium. If the environment lacks a browser or system
# libraries, it prints SKIP and exits 0 by default (API-level assertions are covered by `make demo`);
# set LOOP_E2E_STRICT=1 to make a missing browser a hard failure.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p artifacts .playwright-cli

BASE="${LOOP_E2E_BASE:-http://127.0.0.1:${LOOP_WEB_PORT:-5173}}"
API="${LOOP_E2E_API:-http://127.0.0.1:${LOOP_API_PORT:-8000}}"
STRICT="${LOOP_E2E_STRICT:-0}"
AUTH_MODE="${LOOP_E2E_AUTH_MODE:-dev}"
KC_USER=""
KC_PASSWORD=""

say() { printf '\033[36m[e2e]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[e2e]\033[0m %s\n' "$*"; }
skip() {
  warn "SKIP: $*"
  warn "Hint: first run 'npm i -g @playwright/cli && playwright-cli install-browser' and 'make up';"
  warn "     a graphics-less environment can use 'make demo' for an API-equivalent assertion set."
  if [ "$STRICT" = "1" ]; then
    exit 1
  fi
  exit 0
}

# The negative network path removes the allow-listed peer and rewrites this file.
# Back it up now and restore on every exit path so repeated E2E runs are idempotent.
PEERS_FILE="${LOOP_ALLOWED_PEERS_FILE:-keys/allowed_peers.txt}"
PEERS_BACKUP=""
if [ -f "$PEERS_FILE" ]; then
  PEERS_BACKUP="$(mktemp)"
  cp "$PEERS_FILE" "$PEERS_BACKUP"
fi
FLOW=""
cleanup() {
  if [ -n "$FLOW" ]; then
    rm -f "$FLOW"
  fi
  if [ -n "$PEERS_BACKUP" ]; then
    cp "$PEERS_BACKUP" "$PEERS_FILE"
    rm -f "$PEERS_BACKUP"
  else
    rm -f "$PEERS_FILE" 2>/dev/null || true
  fi
}
trap cleanup EXIT

command -v playwright-cli >/dev/null || skip "playwright-cli not installed (npm i -g @playwright/cli)"

curl -fsS "$API/healthz" >/dev/null 2>&1 || skip "backend not ready ($API/healthz)"
curl -fsS "$BASE/" >/dev/null 2>&1 || skip "frontend not ready ($BASE)"
if ! curl -fsS "$BASE/" | grep -q "Loop Security Agent Console"; then
  skip "$BASE is not the Loop console (possibly occupied by another app): specify the correct port with LOOP_WEB_PORT"
fi

# The browser flow must exercise the same auth backend that is actually running.
BACKEND_MODE="$(curl -fsS "$API/api/status" | python3 -c 'import json,sys; print(json.load(sys.stdin)["auth"]["mode"])' 2>/dev/null || true)"
if [ "$BACKEND_MODE" != "$AUTH_MODE" ]; then
  skip "backend auth mode is '$BACKEND_MODE' but LOOP_E2E_AUTH_MODE='$AUTH_MODE' (start the matching stack with 'make up')"
fi
if [ "$AUTH_MODE" = "keycloak" ]; then
  if [ ! -s artifacts/keycloak-e2e.env ]; then
    skip "Keycloak test credentials are missing (run 'make up' with LOOP_AUTH_MODE=keycloak first)"
  fi
  # shellcheck disable=SC1091
  . artifacts/keycloak-e2e.env
  KC_USER="${LOOP_KC_TEST_USER:-}"
  KC_PASSWORD="${LOOP_KC_TEST_PASSWORD:-}"
  if [ -z "$KC_USER" ] || [ -z "$KC_PASSWORD" ]; then
    skip "Keycloak test credentials are incomplete in artifacts/keycloak-e2e.env"
  fi
elif [ "$AUTH_MODE" != "dev" ]; then
  skip "unsupported LOOP_E2E_AUTH_MODE=$AUTH_MODE (expected dev or keycloak)"
fi

say "opening browser and loading $BASE"
if ! playwright-cli open --browser=chromium "$BASE" > artifacts/e2e-open.log 2>&1; then
  REASON="$(grep -m1 -oE "error while loading shared libraries: [^ ]+|Chromium distribution '[^']+' is not found|Executable doesn't exist.*" artifacts/e2e-open.log || true)"
  skip "browser launch failed: ${REASON:-see artifacts/e2e-open.log}"
fi

say "running end-to-end flow ($BASE, auth=$AUTH_MODE)"
FLOW="$(mktemp)"
LOOP_E2E_BASE="$BASE" LOOP_E2E_MODE="$AUTH_MODE" \
LOOP_E2E_KC_USER="$KC_USER" LOOP_E2E_KC_PASSWORD="$KC_PASSWORD" \
python3 - "$FLOW" <<'PY'
import os
import sys

text = open("scripts/e2e-flow.js", encoding="utf-8").read()
for placeholder, value in (
    ("__E2E_BASE__", os.environ["LOOP_E2E_BASE"]),
    ("__E2E_AUTH_MODE__", os.environ["LOOP_E2E_MODE"]),
    ("__E2E_KC_USER__", os.environ["LOOP_E2E_KC_USER"]),
    ("__E2E_KC_PASSWORD__", os.environ["LOOP_E2E_KC_PASSWORD"]),
):
    text = text.replace(placeholder, value)
open(sys.argv[1], "w", encoding="utf-8").write(text)
PY
set +e
RESULT="$(playwright-cli run-code "$(cat "$FLOW")" 2>&1)"
CODE=$?
set -e

printf '%s\n' "$RESULT"

playwright-cli screenshot --filename=artifacts/e2e-console.png >/dev/null 2>&1 || true

if [ "$CODE" != "0" ] || ! printf '%s' "$RESULT" | grep -q "E2E_PASS"; then
  playwright-cli close >/dev/null 2>&1 || true
  printf '\033[31m[e2e] FAILED\033[0m: see the assertion output above and artifacts/e2e-console.png\n'
  exit 1
fi

SCREEN="${LOOP_E2E_SCREEN_URL:-http://127.0.0.1:${LOOP_SCREEN_PORT:-4173}}"
if curl -fsS "$SCREEN/" >/dev/null 2>&1; then
  say "ops-screen reachable at $SCREEN; running optional smoke check"
  SCREEN_RESULT="$(playwright-cli run-code "async page => {
    await page.goto('$SCREEN', { waitUntil: 'domcontentloaded' });
    await page.getByRole('heading', { name: 'Loop · 运维态势大屏' }).waitFor({ timeout: 15000 });
    await page.getByText('核心指标', { exact: true }).waitFor({ timeout: 10000 });
    const toggle = page.getByRole('button', { name: '演示模式' });
    await toggle.waitFor({ timeout: 10000 });
    await toggle.click();
    await page.getByRole('button', { name: '值守模式' }).waitFor({ timeout: 10000 });
    return 'SCREEN_PASS heading, core metrics and mode toggle';
  }" 2>&1)"
  printf '%s\n' "$SCREEN_RESULT"
  if ! printf '%s' "$SCREEN_RESULT" | grep -q "SCREEN_PASS"; then
    printf '\033[31m[e2e] ops-screen smoke FAILED\033[0m\n'
    exit 1
  fi
else
  say "ops-screen not reachable at $SCREEN; skipping optional smoke (set LOOP_E2E_SCREEN_URL to enable)"
fi

playwright-cli close >/dev/null 2>&1 || true
say "passed: $(printf '%s' "$RESULT" | grep -o 'E2E_PASS.*')"
