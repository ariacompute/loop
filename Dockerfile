# syntax=docker/dockerfile:1.7
#
# Loop 容器镜像：后端（API + MCP + 隧道）+ 已构建的前端产物。
#
# 两个阶段：
#   web      用 Node 22 跑 `tsc --noEmit && vite build`，产物拷进运行镜像；
#   runtime  用 uv 按 uv.lock 冻结安装依赖，非 root 运行。
#
# 布局约定（不可随意调整）：`src/loop/app.py` 用
# `Path(__file__).resolve().parents[2] / "web" / "dist"` 找静态产物，
# 因此运行镜像必须保持 `/app/src/loop/...` 与 `/app/web/dist` 的相对位置。
#
# 安全姿态（务必阅读）：
#   本镜像**不含 tailcat 二进制**（`LOOP_TAILCAT_REF` 在仓库里仍是占位值），
#   因此显式设置 `LOOP_ALLOW_INSECURE_TUNNEL=1`，隧道降级为进程内回环代理，
#   `/api/status` 会标注 `e2e_encrypted=false`。这不是生产配置：
#   需要真实 WireGuard E2E 时，把可执行的 tailcat 挂到 `/app/bin/tailcat`，
#   并把 `LOOP_ALLOW_INSECURE_TUNNEL` 改回 0（缺失二进制会成为硬错误）。
#   授权层同理：默认 `LOOP_AUTH_MODE=dev` 便于离线演示，
#   接 Keycloak 时覆盖 `LOOP_AUTH_MODE=keycloak` 与 `LOOP_KC_URL` 等变量。

# ---------- 1. 前端产物 ----------
FROM node:22-bookworm-slim AS web

WORKDIR /app/web

# 先只拷依赖清单，让 npm ci 这一层可被缓存。
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY web/ ./
RUN npm run build

# ---------- 2. 运行期 ----------
FROM python:3.12-slim AS runtime

# 版本信息由 release.yml 通过 build-arg 注入；本地 `docker build` 保留 dev 哨兵。
ARG LOOP_VERSION=dev
ARG LOOP_REVISION=unknown
ARG LOOP_CREATED=unknown

LABEL org.opencontainers.image.title="loop" \
      org.opencontainers.image.description="Loop — 通用 Agent OAuth + tailcat + A2A + A2UI 端到端安全 PoC（演示镜像：不安全回环隧道，e2e_encrypted=false）" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="https://github.com/ariacompute/loop" \
      org.opencontainers.image.version="${LOOP_VERSION}" \
      org.opencontainers.image.revision="${LOOP_REVISION}" \
      org.opencontainers.image.created="${LOOP_CREATED}"

# uv 版本与仓库本地版本一致；UV_FROZEN 保证运行期不再解析依赖。
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_FROZEN=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_HTTP_TIMEOUT=120 \
    LOOP_HOST=0.0.0.0 \
    LOOP_API_PORT=8000 \
    LOOP_MCP_PORT=9100 \
    LOOP_TC_PORT=9200 \
    LOOP_AUTH_MODE=dev \
    LOOP_ALLOW_INSECURE_TUNNEL=1 \
    LOOP_TAILCAT_BIN=/app/bin/tailcat \
    LOOP_ALLOWED_PEERS_FILE=/app/keys/allowed_peers.txt \
    LOOP_AUDIT_PATH=/app/artifacts/audit.jsonl \
    LOOP_WEB_ORIGIN=http://127.0.0.1:8000 \
    LOOP_LOG_LEVEL=INFO

WORKDIR /app

# 依赖层：pyproject.toml 的 readme 指向 README.md，必须一起拷入。
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project

COPY src ./src
RUN uv sync --frozen

# 前端产物 + 运行期目录（keys/ bin/ artifacts/ 已 gitignore，镜像内重建）。
COPY --from=web /app/web/dist ./web/dist
RUN mkdir -p /app/keys /app/bin /app/artifacts \
    && printf '%s\n' "peer-loop-agent-dev" > /app/keys/allowed_peers.txt

# 非 root 运行；审计文件与白名单需要在运行期可写。
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin loop \
    && chown -R loop:loop /app/.venv /app/keys /app/artifacts /app/web

USER loop

EXPOSE 8000 9100

# 只判 HTTP 200：不安全隧道下 /healthz 的 ok 可能为 false，但那不是"进程没起来"。
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).read(1)"]

CMD ["/app/.venv/bin/loop"]
