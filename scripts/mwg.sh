#!/usr/bin/env bash
# Unified entry point: invoke the modern-web-guidance CLI with a runtime that meets requirements (Node >= 22).
#
# Usage: bash scripts/mwg.sh <search|retrieve|legacy-scan|list|install|...> [args...]
#
# The reason we do not call npx directly: modern-web-guidance requires Node >= 22, while the project's
# main pipeline only depends on Node 20. Here we prefer a node that meets the version; if none is found we
# print a fallback note and exit 0, never blocking the caller.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export DISABLE_TELEMETRY=1

MWG_VERSION="${LOOP_MWG_VERSION:-1.0.0}"
MIN_MAJOR=22

say() { printf '\033[36m[mwg]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[mwg]\033[0m %s\n' "$*" >&2; }

node_major() {
  "$1" -p 'process.versions.node.split(".")[0]' 2>/dev/null
}

usable() { # $1 = node executable path
  [ -n "$1" ] && [ -x "$1" ] || return 1
  local major
  major="$(node_major "$1")"
  [ -n "$major" ] && [ "$major" -ge "$MIN_MAJOR" ] 2>/dev/null
}

resolve_node_bin() {
  local candidate
  for candidate in \
    "${LOOP_MWG_NODE:-}" \
    "$(command -v node 2>/dev/null)" \
    "$HOME"/.nvm/versions/node/v*/bin/node \
    /usr/local/n/versions/node/*/bin/node \
    /usr/local/bin/node \
    /usr/bin/node; do
    [ -n "$candidate" ] || continue
    if usable "$candidate"; then
      dirname "$candidate"
      return 0
    fi
  done
  return 1
}

if ! NODE_BIN_DIR="$(resolve_node_bin)"; then
  warn "No Node >= ${MIN_MAJOR} found; skipping modern-web-guidance (current $(node -v 2>/dev/null || echo 'node missing'))."
  warn "Fallback: read docs/web-guidance.md for the hard constraints before developing; or set LOOP_MWG_NODE=<path to node 22>."
  exit 0
fi

export PATH="$NODE_BIN_DIR:$PATH"
say "node $(node -v) -> modern-web-guidance@${MWG_VERSION}"
exec npx -y "modern-web-guidance@${MWG_VERSION}" "$@"
