#!/usr/bin/env bash
# Browser end-to-end verification: consent auth -> streamed render -> interaction feedback ->
# two-gate state -> scope-denied (SCOPE_DENIED) -> recover -> peer-removed (PEER_NOT_ALLOWED)
# -> audit matrix -> revocation -> lost authorization.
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

FLOW=""
trap 'rm -f "$FLOW"' EXIT

command -v playwright-cli >/dev/null || skip "playwright-cli not installed (npm i -g @playwright/cli)"

curl -fsS "$API/healthz" >/dev/null 2>&1 || skip "backend not ready ($API/healthz)"
curl -fsS "$BASE/" >/dev/null 2>&1 || skip "frontend not ready ($BASE)"
if ! curl -fsS "$BASE/" | grep -q "Loop Security Agent Console"; then
  skip "$BASE is not the Loop console (possibly occupied by another app): specify the correct port with LOOP_WEB_PORT"
fi

say "opening browser and loading $BASE"
if ! playwright-cli open --browser=chromium "$BASE" > artifacts/e2e-open.log 2>&1; then
  REASON="$(grep -m1 -oE "error while loading shared libraries: [^ ]+|Chromium distribution '[^']+' is not found|Executable doesn't exist.*" artifacts/e2e-open.log || true)"
  skip "browser launch failed: ${REASON:-see artifacts/e2e-open.log}"
fi

say "running end-to-end flow ($BASE)"
FLOW="$(mktemp)"
sed "s|__E2E_BASE__|$BASE|" scripts/e2e-flow.js > "$FLOW"
set +e
RESULT="$(playwright-cli run-code "$(cat "$FLOW")" 2>&1)"
CODE=$?
set -e

printf '%s\n' "$RESULT"

playwright-cli screenshot --filename=artifacts/e2e-console.png >/dev/null 2>&1 || true
playwright-cli close >/dev/null 2>&1 || true

if [ "$CODE" != "0" ] || ! printf '%s' "$RESULT" | grep -q "E2E_PASS"; then
  printf '\033[31m[e2e] FAILED\033[0m: see the assertion output above and artifacts/e2e-console.png\n'
  exit 1
fi

say "passed: $(printf '%s' "$RESULT" | grep -o 'E2E_PASS.*')"
