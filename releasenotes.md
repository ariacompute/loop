# Loop Release Notes

## 1. Overview

`loop` v0.1.0 is an end-to-end security PoC that chains four layers into one observable
interaction loop: **user consent → private network access → multi-agent delegation →
data-driven UI**. It exists to prove one invariant, not to ship a platform:

> A resource is reachable only when the **network gate** (peer public key in the tailcat
> `--allow` allowlist) **AND** the authorization gate (valid, unrevoked token with the
> required scope) both pass.

Any single failing gate is a denial. A leaked token outside the allowlist, or an
allowlisted peer without a token, cannot read anything.

- Backend: Python 3.12, `uv`, FastAPI, uvicorn, pydantic v2, PyJWT.
- Frontend: React + TypeScript + Vite 5 + Tailwind CSS 3.4.17.
- Authorization: Keycloak container (pinned tag) or offline `LOOP_AUTH_MODE=dev`.
- No database, no persistence: sessions, PKCE state and the revocation list are in memory.

---

## 2. Four Layers

### 2.1 Authorization

- OIDC Authorization Code + **PKCE (S256)**, plus `state` and `nonce`; explicit scopes only.
- `loop-agent` public client with consent screen; demo realm grants `mcp:read` by default,
  `mcp:write` only when explicitly requested.
- **Local verification**: JWKS with a 300 s TTL cache and forced refresh on unknown `kid`;
  signature, `iss`, `aud`, `exp`/`iat`, scope and `jti` revocation are all checked locally,
  so no per-request round trip to the authorization server.
- `dev` mode issues HS256 tokens from an in-process key but keeps every check identical —
  it replaces the issuer, not the security semantics.
- Revocation is immediate: local `jti` deny list plus the Keycloak revoke endpoint.

### 2.2 Network

- tailcat is the only network substrate: out-of-band `tc...` address, WireGuard PSK,
  `--allow` public-key allowlist.
- The CLI is reached through a single adapter (`src/loop/tailcat/`), so upstream changes
  stay contained; a missing binary or a version that misses
  `LOOP_TAILCAT_VERSION_PREFIX` is a **hard error**.
- Explicit downgrade only: `LOOP_ALLOW_INSECURE_TUNNEL=1` switches to an in-process
  loopback proxy and reports `e2e_encrypted=false` in `/api/status` and the console.
- The PSK is referenced by environment-variable **name** only; values never enter config
  objects, logs, audit records or error messages.

### 2.3 Orchestration

- AgentCard is the only capability credential: name, endpoint, capabilities, required
  scopes and declared skills.
- The orchestrator may delegate only to a declared skill; anything else returns
  `CAPABILITY_DENIED` and ends the round with `done{ok:false}`.
- Delegation is visible as it happens: a thinking surface is streamed before the task is
  dispatched, and the specialist's result replaces it in place.
- Specialists speak MCP over the tunnel and always send `Authorization`,
  `X-Loop-Peer-Key` and `X-Loop-Tunnel-Token`.

### 2.4 Presentation

- A2UI minimal transport subset: `create` / `update` / `delete`, strictly increasing
  `seq`, `extra="forbid"`, and a five-widget allowlist (`Card`, `Text`, `Button`, `Input`,
  `List`) with per-prop validation and length caps.
- The client mirrors the same whitelist and rejects a whole message instead of applying it
  partially; unknown kinds, extra props, dangling child references and `seq` rollback are
  all refused with a visible reason.
- Zero code execution: strings are rendered as text nodes only; no `eval`, no
  `dangerouslySetInnerHTML`, no HTML string concatenation.

---

## 3. Security Invariant

- One gate implementation only: `loop.mcp.guard.Guard.verify_request(peer, token, scope)`.
  Both gates are recorded as a `guard_check` audit event, allow or deny.
- Fail-closed on every failure: missing peer, unknown peer, missing token, bad signature,
  expired token, wrong issuer/audience, insufficient scope, revoked token.
- Network gate is evaluated before the authorization gate, so a non-allowlisted peer
  cannot probe token validity.
- Write path is denied by scope: `loop.write_note` requires `mcp:write`, which is not
  granted in the default demo.
- Logging and audit expose only `token:sha256:xxxxxxxx` / `peer:sha256:xxxxxxxx`
  fingerprints.

---

## 4. Console

A dark, glassmorphic control console renders live layer state from `/api/status`:

- **Loop console**: layer badges, consent scopes, token countdown, tunnel mode and
  allowlist size, AgentCard capabilities, orchestration timeline, intent composer,
  A2UI canvas, dual-gate matrix, redacted event stream.
- **Consent & audit**: per-scope "allows / denies", session and revocation controls,
  four-quadrant dual-gate table, read-only audit timeline.
- Components stream in incrementally and patch by `id`; reduced-motion preferences are
  respected and `view-transition` is used as progressive enhancement.

---

## 5. Operations & Delivery

- `make setup / up / demo / test / build / e2e / down / clean` — idempotent by design.
- `make up` starts Keycloak (optional), the tunnel, the API/MCP services and the Vite dev
  server; occupied ports fail fast instead of silently shifting the OAuth callback.
- `make demo` drives real HTTP/SSE through consent, delegation, dual gate, revocation and
  allowlist removal.
- `make e2e` drives a real browser through consent, streaming render, interaction
  round-trip and post-revocation denial; it prints SKIP when no browser is available and
  `LOOP_E2E_STRICT=1` turns that into a failure.
- Container image: multi-stage build (Node 22 → python 3.12 with `uv sync --frozen`),
  non-root uid 10001, HTTP-200 healthcheck. The image deliberately ships **without**
  tailcat, so it runs the explicit insecure loopback and reports `e2e_encrypted=false`.
- CI gates: `ruff check`, `pytest -q`, `tsc --noEmit && vite build` plus `mwg:scan`, and a
  policy job for repo invariants. Releases publish multi-arch images to DockerHub and GHCR
  only after an amd64 smoke test of `/healthz` and the console HTML.

---

## 6. Verification

| Gate | Command | Expected |
| --- | --- | --- |
| Lint | `ruff check src tests scripts` | clean |
| Tests | `uv run pytest -q` | 45 passed |
| Build | `make build` | typecheck + bundle OK |
| API smoke | `make demo` | 6 assertions |
| Browser E2E | `make e2e` | 8 assertions |

`make demo` asserts consent, orchestration + dual gate + render, scope denial on write,
revocation, allowlist removal and health. `make e2e` asserts console load, consent,
streamed metrics render, interaction round-trip, four-quadrant table, revocation toast,
UI losing authorization and `auth.revoked=true`.

---

## 7. Known Limits

This is a PoC, not a production deployment:

- In-memory sessions and revocation: a restart forgets both.
- Single-host demo: loopback proxy or local tailcat, weaker isolation than a real
  cross-machine deployment.
- The tailcat reference is still a placeholder (`pin-in-runbook`) until a tested version is
  recorded in the runbook.
- Keycloak end-to-end is verified manually; automated E2E runs in `dev` mode.
- No rate limiting, audit rotation or external log shipping.
