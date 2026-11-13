#!/usr/bin/env bash
# 安装依赖、准备白名单/PSK、构建 tailcat，并探测 A2UI Python 包可安装性。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p artifacts keys bin

say() { printf '\033[36m[loop]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[loop]\033[0m %s\n' "$*"; }
fail() { printf '\033[31m[loop]\033[0m %s\n' "$*"; exit 1; }

command -v uv >/dev/null || fail "缺少 uv，请先安装 https://docs.astral.sh/uv/"
command -v node >/dev/null || fail "缺少 node（前端需要）"
command -v docker >/dev/null || warn "未找到 docker：Keycloak 模式将不可用，可回退 dev 模式"

say "同步 Python 依赖"
uv sync --extra dev

say "尝试安装 A2A 官方 SDK（可选，失败自动使用内置最小子集）"
if uv sync --extra dev --extra a2a >/dev/null 2>&1; then
  say "a2a-sdk 已可用"
else
  warn "a2a-sdk 安装失败：编排层将使用内置最小 A2A 子集"
fi

if [ -f web/package.json ]; then
  say "安装前端依赖"
  (cd web && npm install --no-fund --no-audit)
fi

PEER="${LOOP_AGENT_PEER_KEY:-peer-loop-agent-dev}"
if [ ! -f keys/allowed_peers.txt ]; then
  printf '%s\n' "$PEER" > keys/allowed_peers.txt
  say "已创建 keys/allowed_peers.txt（含 $PEER）"
fi

if [ ! -f keys/tailcat.psk ]; then
  if command -v openssl >/dev/null; then
    openssl rand -hex 32 > keys/tailcat.psk
  else
    head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > keys/tailcat.psk
  fi
  chmod 600 keys/tailcat.psk
  say "已生成 keys/tailcat.psk（本地文件，已 gitignore）"
fi
warn "真实隧道请先执行：export ${LOOP_PSK_ENV:-LOOP_TAILCAT_PSK}=\$(cat keys/tailcat.psk)"

if [ -x bin/tailcat ]; then
  say "复用已有 bin/tailcat"
elif command -v tailcat >/dev/null; then
  ln -sf "$(command -v tailcat)" bin/tailcat
  say "已链接系统 tailcat"
else
  REF="${LOOP_TAILCAT_REF:-main}"
  say "尝试构建 tailcat（ref=$REF）"
  if GOBIN="$ROOT/bin" go install "github.com/tailscale/tailcat@${REF}" >/dev/null 2>&1; then
    say "tailcat 构建成功：bin/tailcat"
  elif [ "${LOOP_ALLOW_INSECURE_TUNNEL:-0}" = "1" ]; then
    warn "未能获取 tailcat；已因 LOOP_ALLOW_INSECURE_TUNNEL=1 允许回环代理"
  else
    fail "未能获取 tailcat。请按 docs/runbook.md 固定版本构建；本地演示可 export LOOP_ALLOW_INSECURE_TUNNEL=1"
  fi
fi

say "探测 A2UI Python 包可安装性（不影响主链路）"
if timeout 60 uv pip install --dry-run a2ui-core a2ui-agent-sdk >/dev/null 2>&1; then
  echo "a2ui: SDK 可用（优先使用）" > artifacts/a2ui-probe.txt
else
  echo "a2ui: 不可安装，降级为内置最小 Transport 子集（四条硬约束不变）" > artifacts/a2ui-probe.txt
fi
cat artifacts/a2ui-probe.txt

say "完成。下一步：make up"
