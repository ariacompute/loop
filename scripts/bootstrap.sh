#!/usr/bin/env bash
# Install dependencies, prepare the allow-list/PSK, build tailcat, and verify official A2UI/AG-UI packages.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

UV="${LOOP_UV:-uv}"
REF="${LOOP_TAILCAT_REF:-v0.8.0}"
PEER="${LOOP_AGENT_PEER_KEY:-}"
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

if [ ! -f keys/tailcat.psk ]; then
  openssl rand -hex 16 > keys/tailcat.psk 2>/dev/null || "$UV" run python -c "import secrets; open('keys/tailcat.psk','w').write(secrets.token_hex(16))"
  say "Generated keys/tailcat.psk (local file, gitignored)"
  warn "For a real tunnel, first run: export ${LOOP_PSK_ENV:-LOOP_TAILCAT_PSK}=\$(cat keys/tailcat.psk)"
fi

mkdir -p bin
if [ -x bin/tailcat ]; then
  say "Reusing existing bin/tailcat ($(bin/tailcat version 2>/dev/null | head -n 1))"
else
  say "Fetching pinned tailcat (ref=$REF)"
  if ! bash scripts/fetch-tailcat.sh "$REF"; then
    warn "Pinned tailcat could not be fetched (network or checksum failure); the secure tunnel stays disabled"
  fi
fi

# The client identity is the public nodekey that tailcat serve --allow gates on.
# The same value must be used as LOOP_AGENT_PEER_KEY so mcp.guard sees the same peer.
if [ -x bin/tailcat ] && [ -z "$PEER" ]; then
  if [ -s keys/client-default.public ]; then
    PEER="$(head -n 1 keys/client-default.public)"
  else
    # --force is safe here: no public identity has been published yet.
    PEER="$(bin/tailcat genkey --client --key=client-default --force 2>/dev/null | head -n 1)"
  fi
fi
if [ -n "$PEER" ]; then
  printf '%s\n' "$PEER" > keys/allowed_peers.txt
  chmod 600 keys/allowed_peers.txt
  printf '%s\n' "$PEER" > keys/client-default.public
  chmod 600 keys/client-default.public
  say "Ready for the secure tunnel: set LOOP_AGENT_PEER_KEY=$(printf '%s' "$PEER" | cut -c1-22)..."
else
  # Offline fallback keeps the legacy peer name; only the insecure loopback can use it.
  if [ ! -f keys/allowed_peers.txt ]; then
    printf '%s\n' "${LOOP_AGENT_PEER_KEY:-peer-loop-agent-dev}" > keys/allowed_peers.txt
    say "Created keys/allowed_peers.txt for the local insecure demo"
  fi
fi

# A missing binary only blocks the encrypted tunnel at runtime (see tailcat/tunnel.py).
# The pinned ref is explicit; setup degrades with guidance instead of breaking `make setup`.
if [ ! -x bin/tailcat ]; then
  warn "tailcat unavailable (LOOP_TAILCAT_REF=$REF): the secure tunnel stays disabled"
  if [ "${LOOP_ALLOW_INSECURE_TUNNEL:-0}" = "1" ]; then
    warn "'make up' will use the insecure loopback proxy (e2e_encrypted=false)"
  else
    warn "For a local demo, export LOOP_ALLOW_INSECURE_TUNNEL=1 before 'make up', or install the pinned bin/tailcat"
  fi
fi

say "Verifying official A2UI 1.0 and AG-UI 1.0 dependencies"
"$UV" run python -c "import a2ui.core, a2ui.builder.v1_0, ag_ui.core, ag_ui.encoder" || {
  echo "Official A2UI/AG-UI Python packages are required; run 'uv sync'." >&2
  exit 1
}
{
  echo "a2ui: official Python core + builder v1.0 required"
  echo "ag-ui: official protocol required"
  echo "frontend: @a2ui/web_core / @a2ui/react / @ag-ui/client required"
} > artifacts/a2ui-probe.txt

say "Done. Next step: make up"
