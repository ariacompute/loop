#!/usr/bin/env bash
# Run Impeccable front-end rendering checks for Loop.
#
#   scripts/impeccable.sh                       # source scan only (no browser needed)
#   scripts/impeccable.sh http://localhost:5174 # + render scan (needs dev server + Chromium)
#
# The render pass uses Puppeteer, which needs a Chromium. We auto-detect a
# browser from the Playwright cache or the system so no extra download is required.
set -euo pipefail
cd "$(dirname "$0")/.."

WEB=web
URL="${1:-}"

find_chromium() {
  if [ -n "${PUPPETEER_EXECUTABLE_PATH:-}" ] && [ -x "${PUPPETEER_EXECUTABLE_PATH}" ]; then
    echo "${PUPPETEER_EXECUTABLE_PATH}"; return 0
  fi
  local p
  p=$(ls -d "$HOME"/.cache/ms-playwright/chromium-*/chrome-linux*/chrome 2>/dev/null | sort -V | tail -n1)
  if [ -n "$p" ] && [ -x "$p" ]; then echo "$p"; return 0; fi
  for b in google-chrome google-chrome-stable chromium chromium-browser; do
    p=$(command -v "$b" 2>/dev/null) && [ -x "$p" ] && { echo "$p"; return 0; }
  done
  return 1
}

OUTPUT="$(mktemp)"
trap 'rm -f "$OUTPUT"' EXIT

# Impeccable's own exit code is 0 for advisories, so a non-empty JSON findings
# array has to fail the gate explicitly (CI used to stay green with findings).
check_findings() {
  node - "$OUTPUT" <<'NODE'
const fs = require('fs');
const raw = fs.readFileSync(process.argv[2], 'utf8').trim();
let findings;
try {
  findings = JSON.parse(raw);
} catch (error) {
  console.error('!! Impeccable output was not a JSON findings array');
  process.exit(1);
}
if (!Array.isArray(findings)) {
  console.error('!! Impeccable output was not a JSON findings array');
  process.exit(1);
}
if (findings.length > 0) {
  console.error(`!! Impeccable reported ${findings.length} finding(s); failing the gate.`);
  process.exit(1);
}
NODE
}

echo "==> Impeccable: source scan (web/src)"
( cd "$WEB" && npm run --silent impeccable ) | tee "$OUTPUT"
check_findings

if [ -n "$URL" ]; then
  CHROME=$(find_chromium || true)
  if [ -z "$CHROME" ]; then
    echo "!! No Chromium found; skipping render scan." >&2
    echo "!! Install one (e.g. playwright install chromium) or set PUPPETEER_EXECUTABLE_PATH." >&2
    exit 0
  fi
  export PUPPETEER_EXECUTABLE_PATH="$CHROME"
  echo "==> Impeccable: render scan ($URL) using $CHROME"
  ( cd "$WEB" && IMPECCABLE_URL="$URL" npm run --silent impeccable:render ) | tee "$OUTPUT"
  check_findings
fi
