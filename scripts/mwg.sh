#!/usr/bin/env bash
# 统一入口：用满足要求（Node >= 22）的运行时调用 modern-web-guidance CLI。
#
# 用法：bash scripts/mwg.sh <search|retrieve|legacy-scan|list|install|...> [args...]
#
# 之所以不直接调用 npx：modern-web-guidance 要求 Node >= 22，而本项目
# 主链路只依赖 Node 20。这里优先使用满足版本要求的 node，找不到则打印
# 降级提示并以 0 退出，绝不阻断调用方。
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

usable() { # $1 = node 可执行文件路径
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
  warn "未找到 Node >= ${MIN_MAJOR}，跳过 modern-web-guidance（当前 $(node -v 2>/dev/null || echo 'node 缺失')）。"
  warn "降级：请手动阅读 docs/web-guidance.md 的硬约束后继续开发；或设置 LOOP_MWG_NODE=<node22 路径>。"
  exit 0
fi

export PATH="$NODE_BIN_DIR:$PATH"
say "node $(node -v) → modern-web-guidance@${MWG_VERSION}"
exec npx -y "modern-web-guidance@${MWG_VERSION}" "$@"
