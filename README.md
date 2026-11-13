# loop

**Agent OAuth + tailcat + A2A + A2UI — end-to-end security PoC.**

`loop` connects four layers into one observable interaction loop, and proves a single
security invariant:

> A resource is reachable only when the **network gate** (peer key in the tailcat
> `--allow` allowlist) **AND** the **authorization gate** (valid, unrevoked token with
> the required scope) both pass.

| Layer | Tech | Responsibility |
| --- | --- | --- |
| Authorization | OIDC / Keycloak + PKCE/DPoP-ready | user consent, explicit scope, revocable token |
| Network | [tailcat](https://github.com/tailscale/tailcat) | out-of-band `tc...` address, WireGuard PSK, `--allow` allowlist |
| Orchestration | A2A (Agent Card / Task) | capability discovery and delegation |
| Presentation | A2UI (minimal transport subset) | UI as data, schema validation, component whitelist, zero code execution |

```
Browser (React + TS)
  └─ A2UI renderer  ←SSE──  API (FastAPI)
                              └─ Orchestrator (A2A) → Specialist
                                                        └─ tunnel (tailcat) → MCP server
                                                                                └─ Guard: network ∧ auth
```

## Quick start

```bash
make setup     # uv sync, npm install, prepare allowlist/PSK, build/probe tailcat
make up        # Keycloak (optional) → backend (API + MCP + tunnel) → frontend
make demo      # API-level end-to-end smoke over real HTTP/SSE
make test      # pytest: 45 tests incl. five security assertions
make e2e       # browser flow: consent → stream → interaction → revoke
make down
```

Open the console at <http://127.0.0.1:5173>.

### Offline mode

No Keycloak / no tailcat binary? The demo still runs end to end:

```bash
export LOOP_AUTH_MODE=dev              # in-process HS256 issuer, real signature/scope/revoke checks
export LOOP_ALLOW_INSECURE_TUNNEL=1    # loopback proxy instead of WireGuard; status shows e2e_encrypted=false
make demo
```

The downgrade is always explicit — it is surfaced in `/api/status` and in the console's
network panel. Security semantics (dual gate, scope, revocation) are **not** relaxed.

## What gets asserted

| Scenario | Expected |
| --- | --- |
| valid peer + valid `mcp:read` token | allowed |
| valid peer + missing token | denied `NO_TOKEN` |
| valid peer + token without `mcp:write` | denied `SCOPE_DENIED` |
| revoked token | denied `TOKEN_REVOKED` |
| peer removed from allowlist | denied `PEER_NOT_ALLOWED` |
| unknown component / extra field / arbitrary prop | rejected by A2UI schema |
| skill not declared in Agent Card | denied `CAPABILITY_DENIED` |

## Console

A dark, glassmorphic control console renders live layer state from `/api/status`:

| Page | Contents |
| --- | --- |
| Loop console | scopes + token countdown, tunnel/allowlist, AgentCard capabilities, orchestration timeline, intent composer, A2UI canvas, dual-gate matrix, redacted event stream |
| Consent & audit | per-scope "allows / denies", revoke & session controls, four-quadrant dual-gate table, read-only audit timeline |

The renderer never evaluates strings: `A2UIComponent`s are validated against the widget and
prop whitelist before they enter state, and unknown kinds, extra props or dangling child
references are rejected with a visible reason instead of being rendered.

## Directory

```
src/loop/      backend (oauth / tailcat / a2a / a2ui / mcp)
web/           frontend console (React + TS + Vite + Tailwind)
tests/        pytest
docs/          architecture / protocol / security / runbook / web-guidance
scripts/       bootstrap / run-demo / stop-demo / demo / e2e / impeccable
```

## Docs

- [docs/architecture.md](docs/architecture.md) — layered design and data flow
- [docs/protocol.md](docs/protocol.md) — A2UI transport subset, SSE events, Agent Card
- [docs/security.md](docs/security.md) — four boundaries, threat model, audit fields
- [docs/runbook.md](docs/runbook.md) — version pinning, ports, troubleshooting
- [docs/web-guidance.md](docs/web-guidance.md) — authoritative frontend guidance, sourced from
  [GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance)
  (`make web-guidance`, then `npm --prefix web run mwg:search -- "<use case>"`)

## Front-end rendering checks

Loop adopts [Impeccable](https://www.impeccable.style) as its front-end rendering
checker, alongside modern-web-guidance. `web/DESIGN.md` and `web/.impeccable/config.json`
encode the console's intentional high-density, dark, brand-cyan/violet design system,
so the detector surfaces real defects instead of the deliberate aesthetic.

- `make impeccable` — source scan (no browser needed)
- `make impeccable URL=http://localhost:5174` — also run the live render scan
  (needs the dev server and a Chromium; auto-detected from the Playwright cache)
- `npm --prefix web run impeccable` / `impeccable:render` — lower-level scripts

The initial render scan reported 50 issues: the 6 genuine `low-contrast` defects
(`text-slate-500` → `text-slate-400`) were fixed, and the remaining 44 are sanctioned
by the design-system contract in `web/.impeccable/config.json`.

## License

MIT © 2026 Aria Compute
