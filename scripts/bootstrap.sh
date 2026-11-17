#!/usr/bin/env bash
# Install dependencies, prepare the allow-list/PSK, build tailcat, and verify official A2UI/AG-UI packages.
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

mkdir -p artifacts

say "Syncing Python dependencies"
"$UV" sync --extra dev

say "Checking for the official A2A SDK (optional; falls back to the built-in minimal subset)"
if "$UV" run python -c "import a2a" 2>/dev/null; then
  say "a2a-sdk is available"
else
  say "a2a-sdk not enabled (optional 'a2a' extra): using the built-in minimal A2A subset"
fi

say "Installing front-end dependencies"
# modern-web-guidance needs Node >= 22 while the main pipeline only needs Node 20;
# mwg.sh resolves its own runtime, so the install-time EBADENGINE notice is expected noise.
( cd web && npm install --no-audit --no-fund --loglevel=error ) || fail "npm install failed"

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
elif [ -f scripts/fetch-tailcat.sh ]; then
  say "Trying to build tailcat (ref=$REF)"
  if bash scripts/fetch-tailcat.sh "$REF" >/dev/null 2>&1 && [ -x bin/tailcat ]; then
    say "tailcat built: bin/tailcat"
  fi
fi

# A missing binary only blocks the encrypted tunnel at runtime (see tailcat/tunnel.py).
# LOOP_TAILCAT_REF is still a placeholder, so setup must degrade with guidance instead of
# breaking `make setup`; the secure path stays a hard error until a pinned binary exists.
if [ ! -x bin/tailcat ]; then
  warn "tailcat unavailable (LOOP_TAILCAT_REF=$REF): the secure tunnel stays disabled"
  if [ "${LOOP_ALLOW_INSECURE_TUNNEL:-0}" = "1" ]; then
    warn "'make up' will use the insecure loopback proxy (e2e_encrypted=false)"
  else
    warn "For a local demo, export LOOP_ALLOW_INSECURE_TUNNEL=1 before 'make up', or install a pinned bin/tailcat"
  fi
fi

say "Verifying official A2UI 1.0 and AG-UI 1.0 dependencies"
"$UV" run python -c "import a2ui, a2ui_agent, ag_ui.core, ag_ui.encoder" || {
  echo "Official A2UI/AG-UI Python packages are required; run 'uv sync'." >&2
  exit 1
}
{
  echo "a2ui: official Python core required"
  echo "ag-ui: official protocol required"
  echo "frontend: @a2ui/web_core / @a2ui/react / @ag-ui/client required"
} > artifacts/a2ui-probe.txt

say "Done. Next step: make up"
