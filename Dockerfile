# syntax=docker/dockerfile:1.7
#
# Loop container image: backend (API + MCP + tunnel) + prebuilt front-end assets.
#
# Two stages:
#   web      runs `tsc --noEmit && vite build` with Node 22; artifacts copied into the runtime image.
#   runtime  installs dependencies frozen from uv.lock via uv; runs as non-root.
#
# Layout contract (do not change casually): `src/loop/app.py` locates static
# assets via `Path(__file__).resolve().parents[2] / "web" / "dist"`, so the
# runtime image must keep the relative position of `/app/src/loop/...` and `/app/web/dist`.
#
# Security posture (read this carefully):
#   This image does **not** bundle the tailcat binary (`LOOP_TAILCAT_REF` is still
#   a placeholder in the repo), so `LOOP_ALLOW_INSECURE_TUNNEL=1` is set explicitly,
#   degrading the tunnel to an in-process loopback proxy; `/api/status` reports
#   `e2e_encrypted=false`. This is NOT a production config:
#   for real WireGuard E2E, mount an executable tailcat at `/app/bin/tailcat`
#   and set `LOOP_ALLOW_INSECURE_TUNNEL` back to 0 (a missing binary becomes a hard error).
#   The auth layer is analogous: `LOOP_AUTH_MODE=dev` by default for offline demos;
#   to use Keycloak, override `LOOP_AUTH_MODE=keycloak` and variables such as `LOOP_KC_URL`.

# ---------- 1. Front-end assets ----------
FROM node:22-bookworm-slim AS web

WORKDIR /app/web

# Copy only the dependency manifests first so the npm ci layer can be cached.
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY web/ ./
RUN npm run build

# ---------- 2. Runtime ----------
FROM python:3.12-slim AS runtime

# Version metadata is injected via build-arg by release.yml; a local `docker build` keeps the dev sentinel.
ARG LOOP_VERSION=dev
ARG LOOP_REVISION=unknown
ARG LOOP_CREATED=unknown

LABEL org.opencontainers.image.title="loop" \
      org.opencontainers.image.description="Loop — universal Agent OAuth + tailcat + A2A + A2UI end-to-end security PoC (demo image: insecure loopback tunnel, e2e_encrypted=false)" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="https://github.com/ariacompute/loop" \
      org.opencontainers.image.version="${LOOP_VERSION}" \
      org.opencontainers.image.revision="${LOOP_REVISION}" \
      org.opencontainers.image.created="${LOOP_CREATED}"

# uv version matches the repo-local version; UV_FROZEN guarantees no dependency resolution at runtime.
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

# Dependency layer: pyproject.toml's readme points to README.md, so copy it together.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project

COPY src ./src
COPY harness ./harness
COPY migrations ./migrations
RUN uv sync --frozen

# Front-end assets + runtime dirs (keys/ bin/ artifacts/ are gitignored and rebuilt inside the image).
COPY --from=web /app/web/dist ./web/dist
RUN mkdir -p /app/keys /app/bin /app/artifacts \
    && printf '%s\n' "peer-loop-agent-dev" > /app/keys/allowed_peers.txt

# Run as non-root; the audit file and allow-list must be writable at runtime.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin loop \
    && chown -R loop:loop /app/.venv /app/keys /app/artifacts /app/web

USER loop

EXPOSE 8000 9100

# Only assert HTTP 200: with the insecure tunnel /healthz may report ok=false, but that does not mean "process not up".
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).read(1)"]

CMD ["/app/.venv/bin/loop"]
