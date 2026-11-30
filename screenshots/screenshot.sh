#!/usr/bin/env bash
# Automatic screenshots of the Loop console.
#
#   bash screenshots/screenshot.sh
#
# Drives a real Chromium through the console states and writes PNG files into
# screenshots/<lang>/ for both `en` and `zh` (override with LOOP_SHOT_LANGS,
# or the singular LOOP_SHOT_LANG). The console UI is English-only, so zh files
# use localized filenames. The script itself lives in screenshots/; only the
# generated PNGs are gitignored.
#
# Requires playwright-cli and a usable Chromium, plus a running `make up`.
# As with `make e2e`, a missing browser prints SKIP and exits 0 unless
# LOOP_E2E_STRICT=1 turns it into a hard failure.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BASE="${LOOP_E2E_BASE:-http://127.0.0.1:${LOOP_WEB_PORT:-5173}}"
API="${LOOP_E2E_API:-http://127.0.0.1:${LOOP_API_PORT:-8000}}"
STRICT="${LOOP_E2E_STRICT:-0}"
LANGS="${LOOP_SHOT_LANG:-${LOOP_SHOT_LANGS:-en zh}}"
FLOW=""

say() { printf '\033[36m[shots]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[shots]\033[0m %s\n' "$*"; }
skip() {
  warn "SKIP: $*"
  warn "Hint: first run 'npm i -g @playwright/cli && playwright-cli install-browser' and 'make up';"
  warn "     a graphics-less environment cannot capture browser screenshots."
  if [ "$STRICT" = "1" ]; then
    exit 1
  fi
  exit 0
}

DIRS_JSON="{"
SEPARATOR=""
for lang in $LANGS; do
  mkdir -p "screenshots/$lang"
  DIRS_JSON="${DIRS_JSON}${SEPARATOR}\"${lang}\":\"${ROOT}/screenshots/${lang}\""
  SEPARATOR=","
done
DIRS_JSON="${DIRS_JSON}}"
mkdir -p .playwright-cli

# The captured flow removes the allow-listed peer; restore it on every exit so
# repeated screenshot runs (and the following `make up`) start from a usable stack.
PEERS_FILE="${LOOP_ALLOWED_PEERS_FILE:-keys/allowed_peers.txt}"
PEERS_BACKUP=""
if [ -f "$PEERS_FILE" ]; then
  PEERS_BACKUP="$(mktemp)"
  cp "$PEERS_FILE" "$PEERS_BACKUP"
fi
cleanup() {
  if [ -n "$FLOW" ]; then rm -f "$FLOW"; fi
  playwright-cli close >/dev/null 2>&1 || true
  if [ -n "$PEERS_BACKUP" ]; then
    cp "$PEERS_BACKUP" "$PEERS_FILE"
    rm -f "$PEERS_BACKUP"
  else
    rm -f "$PEERS_FILE" 2>/dev/null || true
  fi
}
trap cleanup EXIT

command -v playwright-cli >/dev/null || skip "playwright-cli not installed (npm i -g @playwright/cli)"

HEALTH="$(curl -fsS "$API/healthz" 2>/dev/null || true)"
[ -n "$HEALTH" ] || skip "backend not ready ($API/healthz)"
PEERS="$(printf '%s' "$HEALTH" | sed -n 's/.*"mcp"[[:space:]]*:[[:space:]]*{[^}]*"allowed_peers"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p')"
if [ "$PEERS" = "0" ]; then
  printf '\033[31m[shots] FAILED\033[0m: the running backend has no allow-listed peer left (a previous flow removed it); run '\''make down && make up'\'' first\n' >&2
  exit 1
fi
curl -fsS "$BASE/" >/dev/null 2>&1 || skip "frontend not ready ($BASE)"
if ! curl -fsS "$BASE/" | grep -q "Loop Security Agent Console"; then
  skip "$BASE is not the Loop console (possibly occupied by another app): specify the correct port with LOOP_WEB_PORT"
fi

# Font hinting/subpixel positioning varies between Chromium launches and shows
# up as ±1 edge pixels. Pin the renderer so snapshots stay within the repo's
# ≤10 px / ≤3-per-channel criterion instead of merely looking identical.
SHOT_CONFIG="$ROOT/.playwright-cli/cli.config.json"
printf '%s\n' '{"browser":{"launchOptions":{"args":["--font-render-hinting=none","--disable-font-subpixel-positioning","--disable-gpu","--force-color-profile=srgb"]}}}' > "$SHOT_CONFIG"

say "opening browser and loading $BASE"
if ! playwright-cli open --browser=chromium --config="$SHOT_CONFIG" "$BASE" > .playwright-cli/shots-open.log 2>&1; then
  REASON="$(grep -m1 -oE "error while loading shared libraries: [^ ]+|Chromium distribution '[^']+' is not found|Executable doesn't exist.*" .playwright-cli/shots-open.log || true)"
  skip "browser launch failed: ${REASON:-see .playwright-cli/shots-open.log}"
fi

say "capturing console states into screenshots/{$(echo "$LANGS" | tr ' ' ',')}"
for lang in $LANGS; do
  rm -f "screenshots/$lang"/*.png
done
FLOW="$(mktemp)"
sed -e "s|__E2E_BASE__|$BASE|g" -e "s|__SHOT_DIRS__|$DIRS_JSON|g" screenshots/screenshot-flow.js > "$FLOW"
set +e
RESULT="$(playwright-cli run-code "$(cat "$FLOW")" 2>&1)"
CODE=$?
set -e

printf '%s\n' "$RESULT"

if [ "$CODE" != "0" ] || ! printf '%s' "$RESULT" | grep -q "SHOT_PASS"; then
  printf '\033[31m[shots] FAILED\033[0m: see the assertion output above\n' >&2
  exit 1
fi

for lang in $LANGS; do
  ( cd "$ROOT" && uv run python screenshots/quantize-png.py "screenshots/$lang" )
done

say "passed: $(printf '%s' "$RESULT" | grep -m1 -o 'SHOT_PASS [0-9].*')"
for lang in $LANGS; do
  say "PNG files: screenshots/$lang/*.png"
done
