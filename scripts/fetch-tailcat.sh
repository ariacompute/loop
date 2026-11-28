#!/usr/bin/env bash
# Fetch the pinned tailcat release binary and verify it against two independent
# sha256 sources: the release checksums.txt and the digest pinned in this file.
# Any mismatch is a hard failure; never install an unverified binary.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

REF="${1:-${LOOP_TAILCAT_REF:-v0.8.0}}"
VERSION="${REF#v}"

say() { printf '\033[36m[fetch-tailcat]\033[0m %s\n' "$*"; }
fail() {
  printf '\033[31m[fetch-tailcat]\033[0m %s\n' "$*" >&2
  exit 1
}

# The repository pins exactly one release. A different ref must be reviewed and
# accompanied by new digests in this file before it can be used.
if [ "$REF" != "v0.8.0" ]; then
  fail "unsupported LOOP_TAILCAT_REF=$REF: update the pinned digests in scripts/fetch-tailcat.sh first"
fi

case "$(uname -m)" in
  x86_64) TARGET=amd64; PINNED=46a243659c28249f42702ecad4af136a388d5c8f7a77a7eaaa77f98495d5ba61 ;;
  aarch64|arm64) TARGET=arm64; PINNED=15146751ae42730c93fa13ebf609c462c8d167bcfda0b67f8f9c337eb4981e99 ;;
  *) fail "unsupported architecture $(uname -m) (expected x86_64 or aarch64)" ;;
esac

ARCHIVE="tailcat_${VERSION}_linux_${TARGET}.tar.gz"
BASE="https://github.com/tailscale/tailcat/releases/download/${REF}"

command -v curl >/dev/null || fail "curl not found"
command -v sha256sum >/dev/null || fail "sha256sum not found"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

say "downloading $ARCHIVE from $REF"
curl -fsSL --retry 3 -o "$WORK/$ARCHIVE" "$BASE/$ARCHIVE" || fail "release download failed"
curl -fsSL --retry 3 -o "$WORK/checksums.txt" "$BASE/checksums.txt" || fail "checksums.txt download failed"

UPSTREAM="$(awk -v name="$ARCHIVE" '$2 == name { print $1 }' "$WORK/checksums.txt")"
[ -n "$UPSTREAM" ] || fail "$ARCHIVE has no entry in the upstream checksums.txt"
[ "$UPSTREAM" = "$PINNED" ] || fail "upstream digest $UPSTREAM differs from the pinned digest $PINNED"
printf '%s  %s\n' "$PINNED" "$WORK/$ARCHIVE" | sha256sum -c - || fail "archive sha256 verification failed"

tar -xzf "$WORK/$ARCHIVE" -C "$WORK" tailcat || fail "could not extract tailcat from the release archive"
mkdir -p bin
install -m 0755 "$WORK/tailcat" bin/tailcat
say "installed bin/tailcat (ref=$REF, sha256=$PINNED)"
