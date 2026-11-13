#!/usr/bin/env bash
# Install dependencies, prepare the allow-list/PSK, build tailcat, and probe A2UI Python package availability.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

UV="${LOOP_UV:-uv}"
REF="${LOOP_TAILCAT_REF:-pin-in-runbook}"
PEER="${LOOP_AGENT_PEER_KEY:-peer-loop-agent-dev}"
LOOP_PSK_ENV="${LOOP_PSK_ENV:-LOOP_TAILCAT_PSK}"

say() { printf '\033[36m[bootstrap]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[bootstrap]\033[0m %s\n' "$*" >&2; }
fail() {
  warn "$*"
  exit 1
}

command -v "$UV" >/dev/null || fail "uv not found; install from https://docs.astral.sh/uv/ first"
command -v node >/dev/null || fail "node not found (needed for the front-end)"
command -v docker >/dev/null 2>&1 || warn "docker not found: Keycloak mode will be unavailable; dev mode is a fallback"

say "Syncing Python dependencies"
"$UV" sync --extra dev

say "Trying to install the official A2A SDK (optional; falls back to the built-in minimal subset on failure)"
if "$UV" run python -c "import a2a" 2>/dev/null; then
  say "a2a-sdk is available"
else
  warn "a2a-sdk install failed: the orchestration layer will use the built-in minimal A2A subset"
fi

say "Installing front-end dependencies"
( cd web && npm install --no-audit --no-fund ) || fail "npm install failed"

mkdir -p keys
if [ ! -f keys/allowed_peers.txt ]; then
  printf '%s\n' "$PEER" > keys/allowed_peers.txt
  say "Created keys/allowed_peers.txt (contains $PEER)"
fi

if [ ! -f keys/tailcat.psk ]; then
  openssl rand -hex 16 > keys/tailcat.psk 2>/dev/null || "$UV" run python -c "import secrets; open('keys/tailcat.psk','w').write(secrets.token_hex(16))"
  say "Generated keys/tailcat.psk (local file, gitignored)"
  warn "For a real tunnel, first run: export ${LOOP_PSK_ENV:-LOOP_TAILCAT_PSK}=\$(cat keys/tailcat.psk)"
fi

mkdir -p bin
if [ -x bin/tailcat ]; then
  say "Reusing existing bin/tailcat"
elif command -v tailcat >/dev/null 2>&1; then
  ln -sf "$(command -v tailcat)" bin/tailcat
  say "Linked system tailcat"
else
  say "Trying to build tailcat (ref=$REF)"
  if bash scripts/fetch-tailcat.sh "$REF" >/dev/null 2>&1; then
    say "tailcat built: bin/tailcat"
  elif [ "${LOOP_ALLOW_INSECURE_TUNNEL:-0}" = "1" ]; then
    warn "Could not fetch tailcat; insecure loopback proxy allowed because LOOP_ALLOW_INSECURE_TUNNEL=1"
  else
    fail "Could not fetch tailcat. Build it at a pinned version per docs/runbook.md; for local demo set LOOP_ALLOW_INSECURE_TUNNEL=1"
  fi
fi

say "Probing A2UI Python package availability (does not affect the main pipeline)"
if "$UV" run python -c "import a2ui" 2>/dev/null; then
  echo "a2ui: SDK available (preferred)" > artifacts/a2ui-probe.txt
else
  echo "a2ui: not installable; falling back to built-in minimal Transport subset (four hard constraints unchanged)" > artifacts/a2ui-probe.txt
fi

say "Done. Next step: make up"
