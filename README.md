<div align="center">
<a name="readme-top"></a>

# loop

**Agent OAuth + tailcat + A2A + A2UI — the end-to-end agent security framework.**

**English** · [简体中文](./README_cn.md) · [Releases][releases] · [Issues][issues]

[![][badge-release]][releases] [![][badge-ci]][ci] [![][badge-license]][license]
<br/>
[![][badge-stars]][stars] [![][badge-forks]][forks] [![][badge-docker]][docker]
</div>

<details>
<summary><kbd>Table of contents</kbd></summary>

#### TOC

**Get started**

- [✨ Features](#-features)

**Build & ship**

- [⌨️ Develop](#-develop)
- [🧪 Test](#-test)
- [📦 Release](#-release)

**Governance**

- [📝 License](#-license)
- [🤝 Engineering conventions](#-engineering-conventions)

</details>

`loop` connects four layers — authorization (Agent OAuth), network (tailcat),
orchestration (A2A) and presentation (A2UI) — into one observable interaction loop,
and proves a single security invariant:

> A resource is reachable only when the **network gate** (peer key in the tailcat
> `--allow` allowlist) **AND** the **authorization gate** (valid, unrevoked token with
> the required scope) both pass.

## ✨ Features

| Layer | Tech | Responsibility |
| --- | --- | --- |
| Authorization | OIDC / Keycloak + PKCE/DPoP-ready | user consent, explicit scope, revocable token |
| Network | [tailcat](https://github.com/tailscale/tailcat) | out-of-band `tc...` address, WireGuard PSK, `--allow` allowlist |
| Orchestration | A2A (Agent Card / Task) | capability discovery and delegation |
| Transport | AG-UI 1.0 (official runtime + HTTP/SSE) | standard run/tool/state/reasoning/custom event stream |
| Presentation | A2UI 1.0 (official core / catalog / React renderer) | UI as data, official expressions, component whitelist, no DOM injection |

- **Dual-gate access control** — the network gate (peer key in the tailcat
  `--allow` allowlist) and the authorization gate (valid, unrevoked token with the
  required scope) must *both* pass; either one failing is a denial, so a leaked token
  without an allowlisted peer, or an allowlisted peer without a valid token, can
  neither reach the resource.
- **Local token verification** — JWKS with a 300s TTL cache; a `kid` miss forces one
  refresh. Signature, `iss`, `aud`, `exp`/`iat`, scope and the `jti` revocation table
  are all checked before a request is admitted.
- **Scope-aware delegation** — defaults to `mcp:read`; `mcp:write` exists only to
  demonstrate the "insufficient scope → denied" case. Skills are constrained by the
  Agent Card capability allowlist.
- **A2UI, zero code execution** — components and props are validated against a
  widget/prop whitelist before they enter state; unknown kinds, extra fields or
  dangling child references are rejected with a visible reason. The renderer never
  evaluates strings (no `eval` / `dangerouslySetInnerHTML`).
- **Explicit, observable degradation** — a missing tailcat binary or Keycloak falls
  back to an in-process dev issuer and an insecure loopback tunnel, but only when
  explicitly enabled (`LOOP_AUTH_MODE=dev`, `LOOP_ALLOW_INSECURE_TUNNEL=1`). The
  downgrade is surfaced in `/api/status` and the security semantics are never relaxed.

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## ⌨️ Develop

Prerequisites: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node ≥20.19, and an
optional [Keycloak](https://www.keycloak.org/) container (fixed tag).

```bash
make setup  # uv sync, npm install, prepare allowlist/PSK, build/probe tailcat
make up     # Keycloak (optional) → backend (API + MCP + tunnel) → frontend
make build  # tsc --noEmit && vite build (frontend only)
make down   # stop backend, frontend and Keycloak; remove PID files under artifacts/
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
make test        # pytest: 173 tests at 100% statement coverage, incl. AG-UI 1.0, A2UI 1.0 and dual-gate assertions
make demo        # API-level end-to-end smoke over real AG-UI HTTP/SSE (6 assertions)
make e2e         # browser flow: consent → stream → both two-gate denials → revoke (13 assertions)
make impeccable  # front-end rendering check (source scan; optional live render scan)
```

`make e2e` drives a real Chromium through the full console flow and asserts the
security model end to end through the UI. If no browser or required system library is
present, the script prints **SKIP** and exits 0; set `LOOP_E2E_STRICT=1` to turn that
into a hard failure. On failure it writes `artifacts/e2e-console.png`. The same offline
env (`LOOP_AUTH_MODE=dev`, `LOOP_ALLOW_INSECURE_TUNNEL=1`) works for the browser flow
too — only the issuer and the network substrate are replaced; the dual gate, scope and
revocation checks are unchanged.

### What gets asserted

| Scenario | Expected |
| --- | --- |
| valid peer + valid `mcp:read` token | allowed |
| valid peer + missing token | denied `NO_TOKEN` |
| valid peer + token without `mcp:write` | denied `SCOPE_DENIED` |
| revoked token | denied `TOKEN_REVOKED` |
| peer removed from allowlist | denied `PEER_NOT_ALLOWED` |
| unknown component / extra field / arbitrary prop | rejected by A2UI schema |
| skill not declared in Agent Card | denied `CAPABILITY_DENIED` |

### Front-end rendering checks

Loop adopts [Impeccable](https://www.impeccable.style) as its front-end rendering
checker, alongside modern-web-guidance. `web/DESIGN.md` and `web/.impeccable/config.json`
encode the console's intentional high-density, dark, brand-cyan/violet design system,
so the detector surfaces real defects instead of the deliberate aesthetic.

- `make impeccable` — source scan (no browser needed)
- `make impeccable URL=http://localhost:5174` — also run the live render scan
  (needs the dev server and a Chromium; auto-detected from the Playwright cache)
- `npm --prefix web run impeccable` / `impeccable:render` — lower-level scripts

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
