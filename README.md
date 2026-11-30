<div align="center">
<a name="readme-top"></a>

# loop

**Agent OAuth + tailcat + A2A + AG-UI + A2UI — an end-to-end agent security framework and pluggable platform.**

**English** · [简体中文](./README_cn.md) · [Releases][releases] · [Issues][issues]

[![][badge-release]][releases] [![][badge-ci]][ci] [![][badge-license]][license]
<br/>
[![][badge-stars]][stars] [![][badge-forks]][forks] [![][badge-docker]][docker]
</div>

<details>
<summary><kbd>Table of contents</kbd></summary>

#### TOC

**Get started**

- [🏗️ Architecture](#-architecture)
- [✨ Features](#-features)
- [📸 Screenshots](#-screenshots)

**Build & ship**

- [⌨️ Develop](#-develop)
- [🧪 Test](#-test)
- [📦 Release](#-release)

**Governance**

- [📝 License](#-license)
- [🤝 Engineering conventions](#-engineering-conventions)

</details>

`loop` connects five layers — authorization (Agent OAuth), network (tailcat),
orchestration (A2A), transport (AG-UI 1.0) and presentation (A2UI 1.0) — into one
observable interaction loop, and proves a single security invariant:

> A resource is reachable only when the **network gate** (client nodekey in the
> `tailcat serve --allow` allowlist, rejected at the WireGuard handshake) **AND** the
> **authorization gate** (valid, unrevoked token with the required scope, decided by
> `mcp.guard`) both pass.

## 🏗️ Architecture

**Tech stack** — seven layers from the browser workbench and the standalone ops-screen
down through AG-UI / A2UI / A2A / MCP protocols, the kernel contracts, the component
and plugin platform, the single dual-gate boundary, swappable storage backends and
delivery tooling:

![loop tech stack architecture](arch.png)

**Data flow** — seven steps from intent input through OAuth/OIDC authorization,
AgentCard capability discovery, delegated execution, the four-element envelope plus
three mandatory gates, `Guard.verify_request(...)`, MCP resource calls, and finally
AG-UI SSE / A2UI rendering with Harness feedback:

![loop data flow](dataflow.png)

Simplified Chinese versions are available for the [architecture](arch_cn.png) and
[data flow](dataflow_cn.png) diagrams.

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## ✨ Features

| Layer | Tech | Responsibility |
| --- | --- | --- |
| Authorization | OIDC / Keycloak + PKCE/DPoP-ready | user consent, explicit scope, revocable token |
| Network | [tailcat](https://github.com/tailscale/tailcat) v0.8.0 | out-of-band `tc...` address, WireGuard PSK, serve-side `--allow` nodekey allowlist |
| Orchestration | A2A (Agent Card / Task) | capability discovery and delegation |
| Transport | AG-UI 1.0 (official runtime + HTTP/SSE) | standard run/tool/state/reasoning/custom event stream |
| Presentation | A2UI 1.0 (official core / catalog / React renderer) | UI as data, official expressions, component whitelist, no DOM injection |

- **Agent self-optimization (Harness²)** — the model stays frozen while eight
  editable harness components are improved through task-level `INV`/`DOM` proposals,
  evidence-backed probes and compositing, plus a cross-task experience library. The
  default LLM provider is a deterministic offline mock; real providers are opt-in with
  a host allowlist. See `/api/harness/*` and `harness/base/`.
- **Dual-gate access control** — the network gate (client nodekey in the tailcat
  `serve --allow` allowlist) and the authorization gate (valid, unrevoked token with the
  required scope) must *both* pass; either one failing is a denial, so a leaked token
  without an allowlisted peer, or an allowlisted peer without a valid token, can
  neither reach the resource.
- **Local token verification** — JWKS with a 300s TTL cache; a `kid` miss forces one
  refresh. Signature, `iss`, `aud`, `exp`/`iat`, scope and the `jti` revocation table
  are all checked before a request is admitted.
- **Scope-aware delegation** — defaults to `mcp:read`; `mcp:write` exists only to
  demonstrate the "insufficient scope → denied" case. Skills are constrained by the
  Agent Card capability allowlist.
- **A2UI, zero code execution** — components and props are validated against the
  official widget/prop whitelist before they enter state; unknown kinds, extra fields,
  dangling child references, dangerous keys and oversized payloads are rejected with a
  visible reason. Official core evaluates expressions; the renderer never evaluates
  strings (no `eval` / `dangerouslySetInnerHTML`).
- **Explicit, observable degradation** — a missing tailcat binary or Keycloak falls
  back to an in-process dev issuer and an insecure loopback tunnel, but only when
  explicitly enabled (`LOOP_AUTH_MODE=dev`, `LOOP_ALLOW_INSECURE_TUNNEL=1`). The
  downgrade is surfaced in `/api/status` and the security semantics are never relaxed.

`loop` also provides a **stable kernel + reusable components + domain plugins** platform:
`src/loop/contracts/` (four-element envelope + in-memory storage SPI),
`src/loop/components/` (13 reusable capabilities), `src/loop/plugins/` (manifest
validation, lifecycle, AgentCard skill merging) and `ops-screen/` (standalone coloured
3D dashboard). Vertical domains are customised by plugins; the kernel's security
semantics are never modified.

- **Four elements everywhere** — every AI result carries conclusion, reasoning chain,
  evidence and confidence. Low confidence (`<0.6`) or degraded output forces a human
  gate and cannot be finalised.
- **Three mandatory gates** — before dispatch, before report, before ingest, enforced
  by the workflow state machine; a plugin cannot disable them.
- **Plugins never bypass the dual gate** — all resource access still goes through the
  single `Guard.verify_request(...)`; plugin skills are declared in the Agent Card
  (`plugin_of`) and unknown skills return `CAPABILITY_DENIED`.
- **Standalone ops screen** — `make screen-build` builds `ops-screen/`; its colour
  palette is isolated with `color-scheme: only dark` and does not touch the console's
  monochrome design tokens.
- **Swappable storage backends** — `memory` (default, offline), `postgres` (row-level
  security keyed by the OAuth `sub`) and `agentmem` (HTTP `/v1` for Knowledge + RAG),
  selected with `LOOP_STORAGE_BACKEND`. Plugins use the same SPI in every mode; the
  dual gate is never delegated to the database or the external service.
- **External system integrations** — compute / monitor / ticket / notify adapters with
  a hostname egress allowlist and independent Bearer credentials. Unset URLs return a
  deterministic mock with zero sockets; configured URLs are fail-closed and redacted.
  Enable the sample pack with `LOOP_PLUGIN_PACK=integrations`; outbound calls never
  grant resource access (the dual gate stays in `mcp.guard`).

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 📸 Screenshots

The console — four layers, the live two-gate check and the A2UI canvas in one view:

![loop console — metrics canvas](screenshots/en/03-metrics-canvas.png)

<details>
<summary><kbd>All 8 states · English / 简体中文</kbd></summary>

| # | State | English | 简体中文 |
| --- | --- | --- | --- |
| 01 | Unauthorized console | [PNG](screenshots/en/01-unauthorized.png) | [PNG](screenshots/zh/01-未授权.png) |
| 02 | Authorized | [PNG](screenshots/en/02-authorized.png) | [PNG](screenshots/zh/02-已授权.png) |
| 03 | Metrics canvas (two-gate allow) | [PNG](screenshots/en/03-metrics-canvas.png) | [PNG](screenshots/zh/03-指标画布.png) |
| 04 | Scope denied (`SCOPE_DENIED`) | [PNG](screenshots/en/04-scope-denied.png) | [PNG](screenshots/zh/04-范围拒绝.png) |
| 05 | Peer removed (`PEER_NOT_ALLOWED`) | [PNG](screenshots/en/05-peer-not-allowed.png) | [PNG](screenshots/zh/05-对端拒绝.png) |
| 06 | Audit quadrants | [PNG](screenshots/en/06-audit-quadrants.png) | [PNG](screenshots/zh/06-审计四象限.png) |
| 07 | Token revoked | [PNG](screenshots/en/07-token-revoked.png) | [PNG](screenshots/zh/07-令牌已撤销.png) |
| 08 | Lost authorization | [PNG](screenshots/en/08-lost-authorization.png) | [PNG](screenshots/zh/08-授权已失效.png) |

</details>

The captures are generated by `screenshots/screenshot.sh` (`make screenshots`, Playwright +
Chromium) against a running instance.

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## ⌨️ Develop

Prerequisites: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node ≥20.19, and an
optional [Keycloak](https://www.keycloak.org/) container (fixed tag).

```bash
make setup         # uv sync, npm install (console + ops-screen), allowlist/PSK, tailcat probe
make up            # Keycloak (optional) → backend (API + MCP + tunnel) → console frontend
make backends-up   # optional PostgreSQL + agentmem services (compose profile)
make build         # console: tsc --noEmit && vite build
make screen-build  # ops-screen: tsc --noEmit && vite build (standalone 3D dashboard)
make down          # stop backend, frontend and Keycloak; remove PID files under artifacts/
```

Run `make down` before starting again, or if ports 8000 / 5173 are already occupied:
it stops the backend and Vite dev server (plus the Keycloak container when present) and
clears the PID files in `artifacts/`.

No Keycloak or tailcat binary? The demo still runs end to end:

```bash
export LOOP_AUTH_MODE=dev            # in-process HS256 issuer, real signature/scope/revoke checks
export LOOP_ALLOW_INSECURE_TUNNEL=1  # loopback proxy instead of WireGuard; status shows e2e_encrypted=false
make up                              # backend (API :8000 + MCP :9100 + tunnel) + Vite dev server (:5173)
```

Open the console at <http://127.0.0.1:5173>. The downgrade is always explicit — it is
surfaced in `/api/status` and in the console's network panel; the dual gate, scope and
revocation checks are **not** relaxed.

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 🧪 Test

```bash
make test         # pytest: 546 tests at 100% statement and branch coverage, incl. AG-UI 1.0, A2UI 1.0, storage backends, plugins, harness self-optimization and dual-gate assertions
make demo         # API-level end-to-end smoke over real AG-UI HTTP/SSE (6 assertions)
make e2e          # browser flow: consent → stream → platform APIs → gate/capability negatives → plugin unload → both two-gate denials → revoke (34 baseline assertions; 35 with LOOP_PLUGIN_PACK=integrations; LOOP_E2E_AUTH_MODE=keycloak adds real login/consent for 36/37; optional ops-screen smoke)
make screenshots  # auto-capture 8 console states as PNG into screenshots/en/ + screenshots/zh/
make impeccable   # front-end rendering check (source scan; optional live render scan)
```

`make e2e` drives a real Chromium through the full console flow and asserts the
security model end to end through the UI. If no browser or required system library is
present, the script prints **SKIP** and exits 0; set `LOOP_E2E_STRICT=1` to turn that
into a hard failure. On failure it writes `artifacts/e2e-console.png`. The same offline
env (`LOOP_AUTH_MODE=dev`, `LOOP_ALLOW_INSECURE_TUNNEL=1`) works for the browser flow
too — only the issuer and the network substrate are replaced; the dual gate, scope and
revocation checks are unchanged. When `LOOP_E2E_SCREEN_URL` points at a running ops-screen
(default `http://127.0.0.1:4173`), the script also smoke-checks its heading, core metrics
and mode toggle; otherwise that step is skipped.

### What gets asserted

| Scenario | Expected |
| --- | --- |
| valid peer + valid `mcp:read` token | allowed |
| valid peer + missing token | denied `NO_TOKEN` |
| valid peer + token without `mcp:write` | denied `SCOPE_DENIED` |
| revoked token | denied `TOKEN_REVOKED` |
| peer removed from allowlist | denied `PEER_NOT_ALLOWED` |
| unknown component / extra field / dangerous key / oversized payload | rejected by A2UI 1.0 official core + host safety layer |
| skill not declared in Agent Card | denied `CAPABILITY_DENIED` |

### Front-end rendering checks

Loop adopts [Impeccable](https://www.impeccable.style) as its front-end rendering
checker, alongside modern-web-guidance. `web/DESIGN.md` and `web/.impeccable/config.json`
encode the console's intentional high-density, dark, brand-cyan/violet design system,
so the detector surfaces real defects instead of the deliberate aesthetic.

- `make impeccable` — source scan (no browser needed)
- `make impeccable URL=http://localhost:5174` — also run the live render scan
  (needs the dev server and a Chromium; auto-detected from the Playwright cache)
- `make impeccable URL="http://localhost:5174 http://localhost:5174/fixture.html"` —
  scan several surfaces; the fixture renders the four-element card that the console
  only shows after an AI answer. It is a dev-server-only asset and is not part of
  `web/dist` or the production image
- `npm --prefix web run impeccable` / `impeccable:render` — lower-level scripts
- Any finding (advisories included) makes `make impeccable` exit 1; CI sets
  `LOOP_IMPECCABLE_STRICT=1` so a missing Chromium fails instead of skipping, and
  scans both the console and the fixture in the default e2e matrix.

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 📦 Release

loop ships as a single container image. Build it locally to try the production
packaging:

```bash
docker build -t loop:dev .             # Node 22 builds the frontend → python 3.12 + uv frozen
docker run --rm -p 8000:8000 loop:dev  # in-container LOOP_HOST=0.0.0.0; tunnel is the insecure loopback
```

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 📝 License

MIT.

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 🤝 Engineering conventions

This repository follows Harness Engineering:

- [`AGENTS.md`](AGENTS.md): entry point and directory index for agent engineering context
- [`requirements.md`](requirements.md): requirement spec (scope / errors / acceptance, reviewed by a human before coding)
- [`task.md`](task.md): implementation checklist

Deeper references live under [`docs/`](docs):

- [docs/architecture.md](docs/architecture.md) — layered design and data flow
- [docs/protocol.md](docs/protocol.md) — AG-UI 1.0, A2UI 1.0, MCP Apps, Agent Card
- [docs/security.md](docs/security.md) — four boundaries, threat model, audit fields
- [docs/runbook.md](docs/runbook.md) — version pinning, ports, troubleshooting
- [docs/web-guidance.md](docs/web-guidance.md) — authoritative frontend guidance, sourced from
  [GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance)

<div align="right">

[![][back-to-top]](#readme-top)

</div>

---

<div align="center">

Copyright © 2026 [ariacompute][org]. <br/>
This project is [MIT](./LICENSE) licensed.

</div>

<!-- LINK GROUP -->

[org]: https://github.com/ariacompute
[releases]: https://github.com/ariacompute/loop/releases
[issues]: https://github.com/ariacompute/loop/issues
[ci]: https://github.com/ariacompute/loop/actions/workflows/ci.yml
[stars]: https://github.com/ariacompute/loop/stargazers
[forks]: https://github.com/ariacompute/loop/network/members
[license]: ./LICENSE
[docker]: https://github.com/ariacompute/loop/blob/main/Dockerfile
[badge-release]: https://img.shields.io/github/v/release/ariacompute/loop?labelColor=black&style=flat-square
[badge-ci]: https://img.shields.io/github/actions/workflow/status/ariacompute/loop/ci.yml?labelColor=black&style=flat-square
[badge-license]: https://img.shields.io/github/license/ariacompute/loop?labelColor=black&style=flat-square
[badge-stars]: https://img.shields.io/github/stars/ariacompute/loop?labelColor=black&style=flat-square
[badge-forks]: https://img.shields.io/github/forks/ariacompute/loop?labelColor=black&style=flat-square
[badge-docker]: https://img.shields.io/badge/Docker-image-151515?labelColor=black&style=flat-square&logo=docker
[back-to-top]: https://img.shields.io/badge/-BACK_TO_TOP-151515?style=flat-square
