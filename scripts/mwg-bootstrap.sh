#!/usr/bin/env bash
# 前端 Web 指南自检与本地落地。
#
# 做三件事：
#   1. 确认 web/node_modules 里已安装 modern-web-guidance（缺失则补装）；
#   2. 确认可用于运行 CLI 的 Node >= 22（见 scripts/mwg.sh 的解析逻辑）；
#   3. 把随包分发的 skill 目录软链到 .mwg/skills/，供各类编码 Agent 读取 SKILL.md。
#
# 设计原则：这是「增强」而非主链路，失败只降级提示，默认以 0 退出。
# 需要硬失败时设置 LOOP_MWG_STRICT=1（CI 可用）。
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
  warn "降级：仍可按 docs/web-guidance.md 的硬约束开发，或安装 Node >= 22 后重跑 'make web-guidance'。"
  exit 0
}

command -v npm >/dev/null || fail "未找到 npm，无法安装 ${PKG}"

if [ ! -d "$SRC/skills/${PKG}" ]; then
  say "web/ 未安装 ${PKG}，执行 npm install"
  (cd web && npm install --no-audit --no-fund) || fail "npm install 失败"
fi

[ -d "$SRC/skills/${PKG}" ] || fail "${SRC}/skills/${PKG} 不存在，安装可能不完整"

if ! bash scripts/mwg.sh --version >/dev/null 2>&1; then
  fail "modern-web-guidance CLI 无法运行（通常是没有 Node >= 22）"
fi

mkdir -p ".mwg/skills"
rm -rf "$DEST"
if ln -s "../../${SRC}/skills/${PKG}" "$DEST" 2>/dev/null; then
  say "skill 已链接：${DEST} → ${SRC}/skills/${PKG}"
else
  cp -R "$SRC/skills/${PKG}" "$DEST" || fail "无法落地 skill 目录"
  say "skill 已复制：${DEST}"
fi

say "指南配置：.mwgrc（allowOriginTrials / allowVolatileFeatures 均开启）"
say "检索：npm --prefix web run mwg:search -- \"native dialog\""
say "取回：npm --prefix web run mwg:retrieve -- \"dialog\""
say "回扫：npm --prefix web run mwg:scan"
say "规范：docs/web-guidance.md"
