#!/usr/bin/env bash
# Front-end web guidance self-check and local landing.
#
# Does three things:
#   1. Ensure modern-web-guidance is installed in web/node_modules (install if missing);
#   2. Ensure a Node >= 22 is available to run the CLI (see scripts/mwg.sh resolution logic);
#   3. Symlink the package's bundled skill directory to .mwg/skills/ for coding agents to read SKILL.md.
#
# Design principle: this is an "enhancement", not the main pipeline; failures only degrade with a note and
# exit 0 by default. Set LOOP_MWG_STRICT=1 for a hard failure (usable in CI).
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
STRICT="${LOOP_MWG_STRICT:-0}"
export DISABLE_TELEMETRY=1

PKG="modern-web-guidance"
SRC="web/node_modules/${PKG}"
DEST=".mwg/skills/${PKG}"

say() { printf '\033[36m[mwg]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[mwg]\033[0m %s\n' "$*" >&2; }
fail() {
  warn "$*"
  if [ "$STRICT" = "1" ]; then
    exit 1
  fi
  warn "Fallback: you can still develop per the hard constraints in docs/web-guidance.md, or rerun 'make web-guidance' after installing Node >= 22."
  exit 0
}

command -v npm >/dev/null || fail "npm not found; cannot install ${PKG}"

if [ ! -d "$SRC/skills/${PKG}" ]; then
  say "web/ has no ${PKG}; running npm install"
  (cd web && npm install --no-audit --no-fund --loglevel=error) || fail "npm install failed"
fi

[ -d "$SRC/skills/${PKG}" ] || fail "${SRC}/skills/${PKG} does not exist; installation may be incomplete"

if ! bash scripts/mwg.sh --version >/dev/null 2>&1; then
  fail "modern-web-guidance CLI cannot run (usually no Node >= 22)"
fi

mkdir -p ".mwg/skills"
rm -rf "$DEST"
if ln -s "../../${SRC}/skills/${PKG}" "$DEST" 2>/dev/null; then
  say "skill linked: ${DEST} -> ${SRC}/skills/${PKG}"
else
  cp -R "$SRC/skills/${PKG}" "$DEST" || fail "could not land skill directory"
  say "skill copied: ${DEST}"
fi

say "guidance config: .mwgrc (allowOriginTrials / allowVolatileFeatures both enabled)"
say "search: npm --prefix web run mwg:search -- \"native dialog\""
say "retrieve: npm --prefix web run mwg:retrieve -- \"dialog\""
say "scan: npm --prefix web run mwg:scan"
say "spec: docs/web-guidance.md"
