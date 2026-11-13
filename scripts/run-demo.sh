#!/usr/bin/env bash
# 一键启动：Keycloak（可选）→ 后端（含 MCP 服务与隧道）→ 前端。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p artifacts

say() { printf '\033[36m[loop]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[loop]\033[0m %s\n' "$*"; }
fail() { printf '\033[31m[loop]\033[0m %s\n' "$*"; exit 1; }

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

API_PORT="${LOOP_API_PORT:-8000}"
WEB_PORT="${LOOP_WEB_PORT:-5173}"
MCP_PORT="${LOOP_MCP_PORT:-9100}"
TC_PORT="${LOOP_TC_PORT:-9200}"
AUTH_MODE="${LOOP_AUTH_MODE:-keycloak}"
PEER="${LOOP_AGENT_PEER_KEY:-peer-loop-agent-dev}"

command -v uv >/dev/null || fail "缺少 uv"

# 端口必须是「我们自己的」：被占用时 vite 会静默换端口，导致 OAuth 回调跳到别的应用。
if curl -fsS -m 1 "http://127.0.0.1:$API_PORT/healthz" >/dev/null 2>&1; then
  fail "端口 $API_PORT 已有 Loop 后端在运行：请先 make down"
fi
if curl -fsS -m 1 "http://127.0.0.1:$WEB_PORT/" >/dev/null 2>&1; then
  fail "端口 $WEB_PORT 已被占用：请先 make down，或 export LOOP_WEB_PORT=5174 后重试"
fi
export LOOP_API_PORT="$API_PORT" LOOP_WEB_PORT="$WEB_PORT" LOOP_MCP_PORT="$MCP_PORT" LOOP_TC_PORT="$TC_PORT"

if [ ! -x bin/tailcat ] && ! command -v tailcat >/dev/null; then
  if [ "${LOOP_ALLOW_INSECURE_TUNNEL:-0}" != "1" ]; then
    warn "未找到 tailcat：降级为不安全回环代理（无 WireGuard E2E，仅本机演示）"
    export LOOP_ALLOW_INSECURE_TUNNEL=1
  fi
fi

if [ -f keys/tailcat.psk ] && [ -z "${LOOP_TAILCAT_PSK:-}" ]; then
  export LOOP_TAILCAT_PSK="$(cat keys/tailcat.psk)"
fi

if [ "$AUTH_MODE" = "keycloak" ]; then
  if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
    say "启动 Keycloak（固定 tag 26.0，等待健康检查）"
    if timeout 240 docker compose up -d --wait keycloak; then
      ADMIN_USER="${LOOP_KC_ADMIN_USER:-admin}"
      ADMIN_PASS="${LOOP_KC_ADMIN_PASSWORD:-loop-admin-dev-only}"
      TEST_PASS="${LOOP_KC_TEST_PASSWORD:-loop-dev-only}"
      docker exec loop-keycloak /opt/keycloak/bin/kcadm.sh config credentials \
        --server http://127.0.0.1:8081 --realm master \
        --user "$ADMIN_USER" --password "$ADMIN_PASS" >/dev/null 2>&1 || true
      docker exec loop-keycloak /opt/keycloak/bin/kcadm.sh set-password \
        -r loop --username alice --new-password "$TEST_PASS" >/dev/null 2>&1 || true
      say "Keycloak 就绪：http://127.0.0.1:8081（测试账号 alice / $TEST_PASS，仅本地演示）"
    else
      warn "Keycloak 启动失败：回退 dev 授权模式"
      export LOOP_AUTH_MODE=dev
    fi
  else
    warn "Docker 不可用：回退 dev 授权模式"
    export LOOP_AUTH_MODE=dev
  fi
fi

export LOOP_AGENT_PEER_KEY="$PEER"

say "启动后端（API $API_PORT / MCP $MCP_PORT / 隧道 $TC_PORT）"
nohup uv run loop > artifacts/api.log 2>&1 &
echo $! > artifacts/api.pid

if [ -f web/package.json ]; then
  say "启动前端（$WEB_PORT）"
  (
    cd web
    nohup npm run dev -- --port "$WEB_PORT" --host 0.0.0.0 > ../artifacts/web.log 2>&1 &
    echo $! > ../artifacts/web.pid
  )
fi

say "等待后端健康检查…"
ready=0
for _ in $(seq 1 80); do
  if curl -fsS "http://127.0.0.1:$API_PORT/healthz" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 0.5
done
if [ "$ready" != "1" ]; then
  fail "后端未能就绪，请查看 artifacts/api.log"
fi

echo
say "控制台：  http://127.0.0.1:$WEB_PORT"
say "API：     http://127.0.0.1:$API_PORT"
say "授权模式：${AUTH_MODE}"
if [ "${LOOP_ALLOW_INSECURE_TUNNEL:-0}" = "1" ]; then
  warn "隧道为不安全回环代理（e2e_encrypted=false）"
fi
say "停止：make down"
