#!/usr/bin/env bash
# 浏览器端到端验证：同意授权 → 流式渲染 → 交互回传 → 撤销后拒绝。
#
# 依赖 playwright-cli 与可用的 Chromium。若当前环境缺少浏览器或系统库，
# 默认打印 SKIP 并以 0 退出（API 级断言由 `make demo` 兜底）；
# 设置 LOOP_E2E_STRICT=1 可让缺少浏览器变成硬失败。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p artifacts .playwright-cli

BASE="${LOOP_E2E_BASE:-http://127.0.0.1:${LOOP_WEB_PORT:-5173}}"
API="${LOOP_E2E_API:-http://127.0.0.1:${LOOP_API_PORT:-8000}}"
STRICT="${LOOP_E2E_STRICT:-0}"

say() { printf '\033[36m[e2e]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[e2e]\033[0m %s\n' "$*"; }
skip() {
  warn "SKIP：$*"
  warn "提示：先执行 'npm i -g @playwright/cli && playwright-cli install-browser' 与 'make up'；"
  warn "     无图形依赖的环境可用 'make demo' 完成 API 级等价断言。"
  if [ "$STRICT" = "1" ]; then
    exit 1
  fi
  exit 0
}

command -v playwright-cli >/dev/null || skip "未安装 playwright-cli（npm i -g @playwright/cli）"

curl -fsS "$API/healthz" >/dev/null 2>&1 || skip "后端未就绪（$API/healthz）"
curl -fsS "$BASE/" >/dev/null 2>&1 || skip "前端未就绪（$BASE）"
if ! curl -fsS "$BASE/" | grep -q "Loop 安全智能体控制台"; then
  skip "$BASE 不是 Loop 控制台（可能被其它应用占用）：请用 LOOP_WEB_PORT 指定正确端口"
fi

say "打开浏览器并加载 $BASE"
if ! playwright-cli open --browser=chromium "$BASE" > artifacts/e2e-open.log 2>&1; then
  REASON="$(grep -m1 -oE "error while loading shared libraries: [^ ]+|Chromium distribution '[^']+' is not found|Executable doesn't exist.*" artifacts/e2e-open.log || true)"
  skip "浏览器启动失败：${REASON:-详见 artifacts/e2e-open.log}"
fi

say "执行端到端流程（$BASE）"
FLOW="$(mktemp)"
sed "s|__E2E_BASE__|$BASE|" scripts/e2e-flow.js > "$FLOW"
set +e
RESULT="$(playwright-cli run-code "$(cat "$FLOW")" 2>&1)"
CODE=$?
set -e
rm -f "$FLOW"
printf '%s\n' "$RESULT"

playwright-cli screenshot --filename=artifacts/e2e-console.png >/dev/null 2>&1 || true
playwright-cli close >/dev/null 2>&1 || true

if [ "$CODE" != "0" ] || ! printf '%s' "$RESULT" | grep -q "E2E_PASS"; then
  printf '\033[31m[e2e] 失败\033[0m：请查看上面的断言输出与 artifacts/e2e-console.png\n'
  exit 1
fi

say "通过：$(printf '%s' "$RESULT" | grep -o 'E2E_PASS.*')"
