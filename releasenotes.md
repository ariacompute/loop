# Loop Release Notes

## What's new — v6 assessment follow-up (M30)

- **Deterministic screenshots (P2)**: deferred 4s status/audit polls are flushed on demand,
  `/api/status` expiry is normalised, Chromium font/GPU options are pinned, PNG colours are
  quantised and median-filtered via the Pillow dev dependency, with three identical frames before
  and after. All 16 en/zh snapshots were regenerated in real-tailcat mode; five restart cycles
  produced 0 differing pixels per image, with en/zh byte-identical in every run.
- **Scoped process cleanup (P2)**: `make up` stamps the backend/frontend tree with a one-time
  `LOOP_STACK_ID`; `make down` reaps only stamped PIDs plus verified tailcat children. The global
  `pkill -f vite/python -m loop.app` calls are gone.
- **Error redaction (P2)**: all eight outward exception-class leaks now go through
  `safe_exception_detail`; AG-UI HTTP/SSE, harness LLM, JWKS/token verification and MCP audit no
  longer expose Python class names.
- **Contract and tooling (P3)**: CI job counts and the policy command are aligned with CI,
  release notes no longer claim unverified snapshot regeneration, `LOOP_WEB_READY_ATTEMPTS`
  tunes the console wait, and the PID stat test asserts field 22 semantics.
- **Acceptance** — **546 tests at 100% statement and branch coverage** (4672 statements /
  1146 branches); ruff, build, `mwg:scan` and source Impeccable are clean.

## What's new — v5 assessment follow-up (M29)

- **Deterministic screenshots (P2)**: the capture harness froze the clock, skipped 4s status/audit
  polling, forced log rows into layout, waited for fonts, and wrote a frame only after three
  byte-identical captures. Only snapshot pairs `02`/`03`/`04`/`05` (8 files) were regenerated in
  real-tailcat mode; the claimed cross-restart ≤10 px criterion was not consistently met and is
  revisited in the next section.
- **Scoped PID cleanup (P3)**: tailcat PIDs record `pid:starttime`; `make down` resolves
  `LOOP_TAILCAT_PID_FILE` from env / `.env` / default and verifies token, binary identity or
  captured descendants, and command line before signalling. Tailcat stale files and recycled PIDs
  no longer kill foreign processes; the remaining global `pkill` calls for API/web are fixed next.
- **Contract and startup (P3)**: `requirements.md` §2.2 documents the pid-file variable; `make up`
  now waits for the console homepage as well as `/healthz`, removing the E2E/screenshot race.
- **Acceptance** — **546 tests at 100% statement and branch coverage** (4672 statements /
  1146 branches); demo 6/6, browser E2E 34/34 baseline and 35/35 with the integrations pack.

## What's new — v4 assessment follow-up (M28)

- **Failure-path contract (P2)**: tailcat OS errors (`FileNotFoundError`, `PermissionError`)
  are normalised to `TAILCAT_MISSING`. `POST /api/peers/remove` maps both `LoopError` and
  `OSError` to the structured 503 payload with an `allowlist_update/deny` audit — a missing
  binary no longer produces a bare 500 with no audit trail.
- **Self-healing tunnel (P2)**: a failed rebuild marks the tunnel as pending recovery, so the
  next policy change retries instead of returning 200 while the tunnel stays closed. A
  successful response now carries `rebuilt`; a still-broken rebuild stays a 503.
- **Error codes (P3)**: `/api/status.network.rebuild_error` only carries repository error codes;
  Python exception class names are no longer exposed.
- **Dev-only render fixture (P3)**: `/fixture.html` is served by the dev server only and is no
  longer emitted into `web/dist` / the image; CI asserts the production bundle has no fixture.
- **Reproducible screenshots (P3)**: clock frozen, reduced-motion fallback, transient overlays
  closed, dynamic fingerprints/time/task ids normalised, and only stable frames captured.
  All 16 en/zh snapshots regenerated; `06` is no longer randomly covered by a modal.
- **Scoped process cleanup (P3)**: `LOOP_TAILCAT_PID_FILE` records this stack's tailcat children;
  `make down` reaps only those PIDs (verified by command line) or its own descendants, never
  every `tailcat` process on the host.
- **Acceptance** — **546 tests at 100% statement and branch coverage** (4661 statements /
  1146 branches); demo 6/6, browser E2E 34/34 baseline and 35/35 with the integrations pack,
  source and two-surface render scans clean, ruff/build green.

## What's new — v3 assessment follow-up (M27)

- **Real-tailcat lifecycle (P2)**: `make down` reaps orphaned `serve`/`forward` children by
  process name and waits up to 9s before escalating to SIGKILL.
  `/api/status.network.e2e_encrypted` now drops to false whenever the tunnel is not ready,
  instead of claiming a working WireGuard gate during a port conflict.
- **Four-element card contrast (P2)**: `[step.source]` moved from `slate-500` to
  `slate-400`. A fixed `/fixture.html` render target with a solid `ink-700` backing brings
  this conditionally rendered card under Impeccable's render scan; CI scans the console and
  the fixture, and temporarily restoring the old color was verified to fail with `low-contrast`.
- **Gate that cannot silently skip (P2)**: `LOOP_IMPECCABLE_STRICT=1` in CI turns a missing
  Chromium into `exit 1`; local runs still skip by default. `impeccable.sh` accepts multiple URLs.
- **Screenshots and redaction (P3)**: all 16 en/zh snapshots regenerated after the contrast
  fix; a bare 8-hex value is only treated as pre-redacted for `task_id`, and the E2E audit
  assertion now enforces the same bound as the implementation.
- **Error contract (P3)**: `/api/peers/remove` maps a rebuild `LoopError` to the structured
  HTTP error payload and leaves a `decision=deny` `allowlist_update` audit event.
- **Acceptance** — **540 tests at 100% statement and branch coverage** (4621 statements /
  1132 branches); `make demo` 6 assertions, browser E2E 34/34 baseline and 35/35 with
  `LOOP_PLUGIN_PACK=integrations` (Keycloak 36/37), source and two-surface render scans clean,
  and `make down` leaves no real tailcat process behind.

## What's new — v2 assessment gaps closed

- **Audit detail redaction (P1)**: `AuditLog.record()` is now the single write boundary:
  it recursively fingerprints sensitive `detail` keys (subject, jti, token, peer, psk,
  dsn, task id, …) before the in-memory ring and JSONL see them. Already-fingerprinted
  values stay stable. MCP tool audits, OAuth callbacks, `/api/audit`, plus new unit and
  E2E assertions no longer leave raw subjects in `artifacts/audit.jsonl`.
- **Real-mode tailcat hardening**: the invalid default `LOOP_AGENT_PEER_KEY` is no longer
  appended to a real `--allow` policy (it still works for the insecure loopback demo),
  `.env.example` now lists `LOOP_AUTH_MODE`, `LOOP_TUNNEL_TOKEN`, `LOOP_WEB_ORIGIN` and
  `LOOP_AGENT_PEER_KEY`, and the legacy `LOOP_PSK_ENV` value is optional because the
  real PSK lives inside tailcat's `tc...` address.
- **Recoverable allow-list updates**: `/api/peers/remove` runs the tunnel rebuild in a
  worker thread instead of blocking the API event loop. `set_allowed_peers()` validates
  nodekeys before stopping `serve` and rolls back to the previous policy if a rebuild
  fails; `/api/status.network.rebuild_error` exposes the recoverable failure.
- **Front-end gate**: three remaining `slate-500` canvas text nodes moved to
  `slate-400` for WCAG AA contrast, `web/DESIGN.md` now matches reality, and
  `scripts/impeccable.sh` exits 1 on any finding (advisories included). CI runs the
  render scan in the default e2e matrix using the already-started dev server/Chromium.
- **Privacy and docs**: `/api/status.auth.subject` and `/api/revoke.jti` return only
  fingerprints; §6.2 registry now lists Quay.io, §11.4 records 98 harness tests, and
  the previous release already pinned tailcat v0.8.0 with dual sha256 checks, enforced
  `serve --allow` at the WireGuard handshake and added automated Keycloak E2E.
- **Acceptance** — **540 tests at 100% statement and branch coverage** (4612 statements
  / 1128 branches); `make demo` 6 assertions, browser E2E 34/34 baseline and 35/35 with
  `LOOP_PLUGIN_PACK=integrations` (Keycloak 36/37), source and rendered Impeccable scans
  clean, `mwg:scan` 0 findings, real PostgreSQL RLS assertions and catalog integrity pass.

## What's new — gate impersonation fix and contract hardening

- **Cross-session gate abuse (P0) is closed**: dev `/login` now issues a unique `sub` per
  session, gate task ids are fingerprinted in workflow/orchestrator audits and again when
  `/api/audit` serialises events, and `GATE_PENDING` is published only after the gate is
  registered. A two-session probe now reports `409` for the impersonating session and
  `200` for the owner; no plaintext task id appears in the audit trail.
- **Storage and CI gates are tighter**: legacy primary-key upgrades discover the real
  constraint name, migration failures use `PG_MIGRATION_FAILED` with only a statement index
  and SQLSTATE, `LOOP_PG_SCHEMA` was removed, `pglast` is a dev dependency, and the real
  PostgreSQL CI job adds default grants, a write-side RLS assertion and an ephemeral role
  password. The e2e job now runs both the 34-item baseline and the 35-item plugin-pack
  variant; `scripts/e2e.sh` restores `keys/allowed_peers.txt` on exit.
- **Protocol and plugin contracts**: AgentCard standard capabilities and plugin capabilities
  are separate namespaces, `tools/list` no longer exposes internal `scope`, plugin result
  contract violations and impure dispatch fail closed, token `aud` is checked strictly with
  explicit `LOOP_TOKEN_LEEWAY` (default 0), and gates/dispatch/errors are registered as
  constants with four A2UI-specific error codes.
- **Harness and gate store**: `parallel` mode is genuinely concurrent, the previously
  validated-but-unused `LOOP_HARNESS_*` values now supply request defaults, and
  `GateDecisionStore` is explicitly process-local and fails closed across workers.
  Keycloak `directAccessGrantsEnabled` is disabled.
- **Acceptance** — **529 tests, 100% statement and branch coverage** (4512 statements /
  1088 branches); `make demo` 6 assertions, browser E2E 34/34 baseline and 35/35 with
  `LOOP_PLUGIN_PACK=integrations`, real PostgreSQL 18 read/write RLS and migration checks
  all pass. Unchanged by request: GHCR PAT, CI-hosting decision and web harness UI.

## What's new — browser E2E hardening

- `make e2e` now runs **34 baseline assertions**; with `LOOP_PLUGIN_PACK=integrations`
  it runs **35**, adding a positive human-gate path that approves all three mandatory
  gates before a low-confidence four-element answer is finalised.
- New baseline checks cover `CAPABILITY_DENIED`, `/api/cards.merged` parity, fail-closed
  gate decisions, anonymous `SESSION_MISSING` rejection and immediate AgentCard skill
  removal after plugin unload.
- Fixed a front-end race where an approval response could clear the next pending gate,
  leaving the run stuck in `Orchestrating`; audit tail polling now waits for authentication
  so the console stays clean before login.

## What's new — security contract hardening

- **All three workflow gates are live** — `a2a/orchestrator.py` now evaluates
  `BEFORE_DISPATCH`, `BEFORE_INGEST` and `BEFORE_REPORT`; low-confidence or degraded
  answers require an explicit decision through `POST /api/gates/{task_id}/decision`.
  The harness defaults to `auto_approve=False`, and patch text that tries to bypass
  or disable a gate is rejected structurally.
- **Network and authorization** — tailcat receives `--allow` as argv, PSK is injected
  from `LOOP_PSK_ENV` into a whitelisted child environment, and the binary version
  prefix is enforced by `require()`. `openid` joins the default scopes; ID-token
  nonce and `sub` are bound to the local pending auth.
- **A2UI and plugins** — the official core runs with `STRICT_VALIDATION`; the official
  MCP catalog is vendored and registered server-side. Plugin skills are filtered by
  lifecycle state and AgentCard capability sets, with no silent fallback in
  `choose_skill`.
- **Storage and API** — PostgreSQL RLS uses `set_config('app.subject', %s, true)`,
  `ALTER TABLE ... FORCE ROW LEVEL SECURITY` and `(subject, id)` keys (legacy primary
  keys are upgraded on migrate), with the request subject bound once at the HTTP
  boundary. Revoked sessions are rejected everywhere; `/api/cards.merged` is added
  and every `/api/mcp/call` method goes through the shared `TOOLS` registry and the
  dual gate.
- **Delivery** — CI has ten jobs (including PostgreSQL/RLS and catalog-integrity
  checks, ops-screen build and browser E2E), images carry the harness seeds and
  migrations, the ops-screen reads real `/api/status` metrics, and GHCR publishing
  uses the long-lived `ARIACOMPUTE_TOKEN` PAT.
- **Acceptance** — **510 tests, 100% statement and branch coverage** (4413 statements /
  1062 branches); `make demo` 6 assertions and `make e2e` 34 baseline assertions pass.

## What's new — browser E2E for harness self-optimization

- Extended `make e2e` from 24 to **29 browser assertions**. The new checks run in the
  authenticated browser session and cover `/api/harness/status` and `/api/harness/experience`,
  a browser-triggered offline `/api/harness/optimize` run, run-record lookup, manual version
  promotion and the redacted `layer=harness` audit trail.
- The optimization request uses an empty sample set, so the deterministic mock evaluator
  cannot adopt a candidate or mutate `EXPERIENCE.md`; generated `harness/versions/` are
  now gitignored. CI step name and all acceptance docs were updated to 29 assertions.

## What's new — Harness² agent self-optimization

Inspired by the Harness² (Recursive Agent Harnessing) article and project page, `loop`
now optimises the agent's external harness while keeping the model frozen:

- **Eight editable components** — `systemprompt`, `guardrails`, `memory`,
  `tool_guidance`, `subagents`, `skills`, `scripts`, `plugins`, versioned as files in
  `harness/base/` and `harness/versions/` with atomic writes and content digests.
- **Two-level recursion** — task-level `base → INV/DOM propose → probe → compose →
  select → reflect`, with `k=1..5` and parallel/serial modes; harness-level experience
  is written to `harness/library/EXPERIENCE.md`, indexed through the existing storage
  SPI, retrieved on demand and never silently inherited.
- **Evidence-based adoption** — precision/recall/F1 plus valid-sample ratio and
  regression guards; low-confidence or degraded decisions are blocked by the
  four-element envelope gate. The dual-gate and three-gate invariants are unchanged.
- **Provider SPI** — deterministic offline mock by default (zero sockets); optional
  OpenAI-compatible adapter with hostname allowlist, env-var-name-only credentials and
  fail-closed errors.
- **New API** — `/api/harness/status`, `/versions`, `/versions/{version}`,
  `/experience`, `/runs/{run_id}`, `POST /optimize` and `POST /versions/{version}/promote`.
- **Acceptance** — **510 tests, 100% statement and branch coverage** (4413 statements /
  1062 branches). All new validation, rejection, gate and egress branches are covered.

## What's new — platform (contracts / components / plugins)

This release turns `loop` from an end-to-end security PoC into a **stable kernel +
reusable components + domain plugins** platform. The dual-gate invariant and the
official AG-UI / A2UI protocol stacks are unchanged; vertical domains are now
customised by plugins rather than by editing the kernel.

- **Four-element contract** — `AIAnswerEnvelope` (conclusion / reasoning chain /
  evidence / confidence) is the single AI output shape. Low confidence (`<0.6`) or
  `degraded=true` forces a human gate and blocks finalisation.
- **13 reusable components** — `src/loop/components/`: three-gate HITL workflow,
  ledger, report (Word/PDF), inspection, knowledge, graph, RAG, notify and envelope.
- **Plugin framework** — `src/loop/plugins/`: strict manifest validation (scope
  allowlist, dangerous keys, mandatory gates), register/discover/load/isolate/unload
  lifecycle and AgentCard skill merging (`plugin_of`). All resource access still goes
  through the single `Guard.verify_request(...)`; unknown skills return
  `CAPABILITY_DENIED`.
- **Sample plugin pack** — `plugins/` + `src/loop/verticals/` demonstrate domain
  customisation (installed via `install(runtime)`), with in-memory storage and mock
  external-system adapters.
- **Selectable storage backends** — `LOOP_STORAGE_BACKEND=memory|postgres|agentmem`.
  PostgreSQL/RLS uses the OAuth `sub` as the row subject (`set_config('app.subject', %s, true)`);
  agentmem is reached over HTTP `/v1/knowledge` + `/v1/query` with an independent
  Bearer. Credentials are referenced by env-var name only; errors are redacted and
  fail-closed. The dual-gate check stays in `mcp.guard`.
- **External system integrations** — compute / monitor / ticket / notify adapters with a
  hostname egress allowlist and independent Bearers; unset URLs return a deterministic
  mock with zero sockets, configured URLs are fail-closed and redacted. Opt-in sample
  pack via `LOOP_PLUGIN_PACK=integrations`; outbound calls never grant resource access.
- **Standalone 3D ops screen** — `ops-screen/` (Three.js + ECharts) renders a
  coloured dashboard with `color-scheme: only dark` isolation; the console receives
  `FourElementCard` and `GateApproval` (native `<dialog>`) UI.
- **New endpoints** — `/api/plugins`, `/api/assets(/import)`,
  `/api/inspection/templates`, `/api/knowledge/stale`, `/api/graph/query`,
  `/api/ai-answers/{id}`, `/api/cards` (merged AgentCards).
- **Verification** — 510 tests at 100% statement and branch coverage (4413 statements, 1062 branches, 0 missed);
  `make demo` 6 assertions; both `web/` and `ops-screen/` builds pass.
- **Coverage gate** — `make test` and CI now enforce statement + branch coverage at 100%
  via `--cov-branch --cov-fail-under=100`; the remaining negative-path branches are covered.
- **Browser E2E** — 29 assertions now cover the status/capability shell, the native audit
  dialog, composer presets, catalog / merged cards / platform component APIs and audit
  redaction. An optional ops-screen smoke runs when `LOOP_E2E_SCREEN_URL` is reachable;
  CORS now allows the ops-screen origin so its status poll stays clean.

---

## 1. Overview

`loop` is an end-to-end security PoC that chains four layers into one observable
interaction loop: **user consent → private network access → multi-agent delegation →
data-driven UI**. It exists to prove one invariant, not to ship a platform:

> A resource is reachable only when the **network gate** (peer public key in the tailcat
> `--allow` allowlist) **AND** the authorization gate (valid, unrevoked token with the
> required scope) both pass.

Any single failing gate is a denial. A leaked token outside the allowlist, or an
allowlisted peer without a token, cannot read anything.

- Backend: Python 3.12, `uv`, FastAPI, uvicorn, pydantic v2, PyJWT.
- Frontend: React + TypeScript + Vite 8.3.8 + Tailwind CSS 3.4.17.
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
- Delegation is visible as it happens: a `main` surface is created before dispatch and the
  specialist's result patches it in place, while an `insights` surface carries the
  delegation summary and raw payload.
- Specialists speak MCP over the tunnel and always send `Authorization`,
  `X-Loop-Peer-Key` and `X-Loop-Tunnel-Token`.

### 2.4 Presentation

- **A2UI 1.0 official stack**: wire, catalog, data binding and expressions come from
  `a2ui-core` / `a2ui-agent-sdk` on the server and `@a2ui/web_core` / `@a2ui/react` in the
  browser. The loop-specific `seq`, mirrored whitelist and restricted binding engine are gone.
- Official expressions (`@path`, `@call`) are evaluated by the official core; the host only
  enforces payload size, node/depth limits, component names and prototype-chain key rejection.
- MCP Apps: tool results and UI resources can carry A2UI 1.0 messages, rendered through the
  official MCP catalog. Browser MCP calls are proxied through `/api/mcp/call`; every tool call
  still goes through the single `mcp.guard` two-gate decision.
- AG-UI 1.0 is the only runtime event transport: `RunAgentInput` plus run/steps/text/tool/
  state/reasoning/activity/subagent/custom events over the official HTTP/SSE binding.
  Custom `a2ui.*` / `audit` / `tick` / `done` SSE events have been removed.
- Per-surface state is patched by component id (keyed patch) instead of replacing the whole
  component tree. Zero code execution still holds: strings are text nodes only, no `eval`,
  no `dangerouslySetInnerHTML`, no HTML string concatenation.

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
  A2UI canvas, dual-gate matrix (badge reflects the last orchestration decision,
  allow/deny), redacted event stream.
- **Consent & audit**: per-scope "allows / denies", session and revocation controls,
  four-quadrant dual-gate table, read-only audit timeline, plus a per-event detail view.
- A2UI surfaces stream in incrementally and components patch by `id` (keyed patch); the
  canvas shows per-surface labels and bound-data state. Reduced-motion preferences are
  respected and `view-transition` is used as progressive enhancement.
- Platform-native chrome: notifications are a native `popover` (top layer, real entry and
  exit transitions, `role="status"`), event details open in a native `<dialog>` with
  browser-provided focus containment and `Esc`/backdrop dismissal, and tab switches run
  inside `startViewTransition`.
- Long event lists defer off-screen rows with `content-visibility`, and the composer
  submits through a real `<form>` so IME composition no longer sends half-converted text.
- Accessibility: muted secondary text on dark glass was promoted from `slate-500` to
  `slate-400` to meet WCAG AA 4.5:1 contrast after an Impeccable render scan.

---

## 5. Web Guidance

`web/` is governed by [`GoogleChrome/modern-web-guidance`](https://github.com/GoogleChrome/modern-web-guidance),
adopted as the single authoritative frontend guidance:

- Form: an **agent skill plus a local CLI**, with offline embedding + BM25 retrieval — no
  network, no API key. Every entry point forces `DISABLE_TELEMETRY=1`.
- Wiring: `.mwgrc` at the repo root is the only feature gate (origin trials and volatile
  single-engine features are both enabled); `modern-web-guidance` is a pinned devDependency
  with `mwg:search` / `mwg:retrieve` / `mwg:scan` / `mwg:list` scripts;
  `scripts/mwg-bootstrap.sh` links the bundled skill into `.mwg/skills/` and
  `make web-guidance` runs it end to end.
- Runtime: the CLI needs Node >= 22 while the rest of the project only needs Node 20, so
  `scripts/mwg.sh` resolves a suitable runtime (`LOOP_MWG_NODE`, `node`, nvm, `/usr/local/n`)
  and degrades to a warning instead of breaking `make setup` / `make build`.
- Policy: Baseline first. Experimental guidance may be adopted only with feature detection,
  progressive enhancement and a **synchronous** fallback that matches the previous
  behaviour; APIs that need a registered origin trial token never enter the demo path.
- Normative doc: `docs/web-guidance.md` (workflow, fallback requirements, forbidden
  patterns, e2e selector contract); `AGENTS.md` only carries the pointer and hard rules.

Adopted in this release: native `dialog` / `popover` overlays, same-document view
transitions, `content-visibility` deferral for off-screen rows, IME-safe implicit form
submission, a composited `scaleX` countdown bar with `role="progressbar"`, standard
scrollbar properties, `text-wrap: balance/pretty`, a `prefers-reduced-motion` baseline,
plus official A2UI React rendering with core-managed expressions and no DOM injection.

Front-end rendering is also checked with [Impeccable](https://www.impeccable.style)
(`npx impeccable detect`), which scans both source and a live rendered page for
design-quality and accessibility issues (contrast, overflow, touch-target size,
brand drift). `web/DESIGN.md` and `web/.impeccable/config.json` encode the console's
intentional high-density, dark, brand-cyan/violet design system so the detector
reports real defects instead of the deliberate aesthetic. Run it with
`make impeccable` (source scan, no browser) or `make impeccable URL=http://localhost:5173`
(render scan; needs the dev server and a Chromium, auto-detected from the Playwright cache).

---

## 6. Operations & Delivery

- `make setup / web-guidance / up / demo / test / build / e2e / screenshots / down / clean` —
  idempotent by design; `web-guidance` stays out of `setup` so a restricted registry or
  Node 20 host cannot block the main path.
- `make up` starts Keycloak (optional), the tunnel, the API/MCP services and the Vite dev
  server; occupied ports fail fast instead of silently shifting the OAuth callback.
- `make demo` drives real AG-UI HTTP/SSE through consent, delegation, dual gate, A2UI 1.0
  multi-surface render (`main` / `insights` / `mcp-tool`), revocation and allowlist removal.
- `make e2e` drives a real browser through consent, A2UI 1.0 official-basic-catalog streaming
  render (multiple surfaces + Tabs), interaction round-trip, both two-gate denials
  (`SCOPE_DENIED` on a write intent, `PEER_NOT_ALLOWED` after removing the allow-listed peer)
  and post-revocation denial; `LOOP_PLUGIN_PACK=integrations` adds the human-approval
  positive path (35 assertions). It prints SKIP when no browser is available and
  `LOOP_E2E_STRICT=1` turns that into a failure.
- `make screenshots` replays the console flow and writes 8 PNG states into both
  `screenshots/en/` and `screenshots/zh/` (unauthorized → authorized → metrics → both denials
  → audit quadrants → revoke → lost authorization). The script lives in `screenshots/`,
  `zh/` uses localized filenames because the console UI is English-only, `LOOP_SHOT_LANGS`
  can narrow the output directories. The en/zh PNGs are committed for the README tables,
  and `make clean` leaves them intact.
- Container image: multi-stage build (Node 22 builds `web/dist` → python 3.12 installs from
  `uv.lock` with `uv sync --frozen`), non-root uid 10001, healthcheck that only asserts
  HTTP 200. `/app/src/loop` and `/app/web/dist` keep the layout `app.py` derives the static
  mount from, so the console is served by the API without extra configuration.
- Listen address: `LOOP_HOST` defaults to `127.0.0.1` on a host and is `0.0.0.0` inside the
  image, so port mapping works without weakening the local posture. Exposed ports: 8000
  (API + console) and 9100 (MCP, container-internal by default).
Registries and tags — the version comes from the release tag, never from a Dockerfile
default:

| Registry | Image | Tags |
| --- | --- | --- |
| DockerHub | `docker.io/<DOCKERHUB_USERNAME>/loop` | `<version>` / `latest` / `sha-<commit>` |
| GHCR | `ghcr.io/ariacompute/loop` | `<version>` / `latest` / `sha-<commit>` |

- The image deliberately ships **without** tailcat, so it runs the explicit insecure
  loopback and reports `e2e_encrypted=false`; mounting a real binary at `/app/bin/tailcat`
  and clearing `LOOP_ALLOW_INSECURE_TUNNEL` restores WireGuard E2E. Authorization likewise
  defaults to `dev` so the image works offline; point `LOOP_AUTH_MODE`/`LOOP_KC_URL` at
  Keycloak for the consent flow.

```bash
docker run --rm -p 8000:8000 ghcr.io/ariacompute/loop:latest

# real WireGuard E2E: mount the binary and turn the downgrade switch back off
docker run --rm -p 8000:8000 \
  -v "$PWD/bin/tailcat:/app/bin/tailcat:ro" \
  -e LOOP_ALLOW_INSECURE_TUNNEL=0 \
  ghcr.io/ariacompute/loop:latest
```

- CI gates (ten parallel jobs): `ruff check`, backend pytest, coverage reports, real
  PostgreSQL/RLS and pglast migration parsing, catalog integrity, web build with an
  advisory `mwg:scan`, ops-screen build, browser E2E with a `plugin_pack` matrix,
  Impeccable source scan, and a policy job that fails on tracked credentials, on any
  injection surface in `web/src`, or on missing official A2UI 1.0 / AG-UI 1.0
  dependency anchors. CI touches no secrets.
- Release sequence: `release: published` → amd64 image built with `load: true` → container
  smoke test (`/healthz` returns `layers`, `/` renders the console title) → only then the
  `linux/amd64,linux/arm64` push. `concurrency: release` keeps `:latest` from being
  overwritten by a slower older release. Required settings: `DOCKERHUB_USERNAME`,
  `DOCKERHUB_TOKEN`, `QUAY_USERNAME` / `QUAY_TOKEN`, plus the long-lived
  `ARIACOMPUTE_TOKEN` PAT (`packages: write`) for GHCR.

---

## 7. Verification

| Gate | Command | Expected |
| --- | --- | --- |
| Lint | `ruff check src tests scripts` | clean |
| Tests | `make test` | 529 passed, 100% statement and branch coverage (4512 statements / 1088 branches; AG-UI 1.0 + A2UI 1.0 + platform + storage backends) |
| Guidance wiring | `make web-guidance` | dependency + runtime ready, skill linked; degrades without Node >= 22 |
| Guidance scan | `npm --prefix web run mwg:scan` | 0 findings |
| Rendering check | `make impeccable` | source scan clean (`[]`); render scan 0 findings |
| Build | `make build` && `make screen-build` | console + ops-screen typecheck and bundle OK |
| API smoke | `make demo` | 6 assertions |
| Browser E2E | `make e2e` | 34 baseline assertions (status shell, audit dialog, platform APIs, A2UI 1.0 surfaces/Tabs, dual-gate negatives, gate/capability negatives, plugin lifecycle; 35 with sample plugin pack; optional ops-screen smoke) |
| Policy | `git ls-files -- keys bin artifacts`, `grep -rnE 'dangerouslySetInnerHTML\|innerHTML\|eval\(\|new Function' web/src`, `grep -rq 'ag_ui' src/loop/agui`, `grep -rq 'a2ui.core' src/loop/a2ui` | no stray files, no injection surface, official protocol anchors present |
| Image | `docker build -t loop:dev .` then `/healthz` and `/` | 200 with `layers`; console HTML served from the image |
| Release | `release.yml` on `release: published` | tags appear only after the amd64 smoke passes |

`make demo` asserts consent, orchestration + dual gate + A2UI 1.0 multi-surface render,
scope denial on write, revocation, allowlist removal and health. `make e2e` asserts console
load, consent, streamed metrics render (with metric lines), A2UI 1.0 official catalog surfaces
and Tabs, the dual-gate badge reading allow, interaction round-trip, a
write intent denied with `SCOPE_DENIED`, recovery to allow, a peer-removed request denied
with `PEER_NOT_ALLOWED`, the four-quadrant table, the revocation toast, the UI losing
authorization and `auth.revoked=true`.

The Python test suite now counts **529 tests at 100% statement and branch coverage** (4512 statements,
1088 branches, 0 missed) after the AG-UI 1.0 + A2UI 1.0 migration, the platform build and
Harness² self-optimization: legacy
v0.9 schema/binding tests were removed, and AG-UI event/runtime, official expression, MCP
Apps catalog, host-boundary, contracts/components/plugins and sample-plugin-pack tests
were added, while every dual-gate security assertion remains intact.

An additional browser pass (Chrome 157 over CDP) covered consent, orchestration, the
popover notification opening and auto-dismissing, the audit tab's `aria-current`, the
native modal detail dialog opening and closing on `Esc`, and an empty console error log.

---

## 8. Known Limits

This is a PoC, not a production deployment:

- In-memory sessions and revocation: a restart forgets both.
- Single-host demo: loopback proxy or local tailcat, weaker isolation than a real
  cross-machine deployment.
- The tailcat reference is still a placeholder (`pin-in-runbook`) until a tested version is
  recorded in the runbook.
- Keycloak end-to-end is verified manually; automated E2E runs in `dev` mode.
- No rate limiting, audit rotation or external log shipping.
- The image is a demo posture: no tailcat (`e2e_encrypted=false`), `dev` authorization by
  default, MCP port not published. The arm64 layer is produced under QEMU and has not been
  smoke-tested on a native arm64 host.
- The web guidance CLI needs Node >= 22; on a Node 20-only host retrieval and scanning are
  unavailable and only the written rules in `docs/web-guidance.md` apply.
- Fallback branches for `closedby`, missing `popover` and missing View Transitions have been
  exercised on Chrome only; WebKit and Firefox still need manual regression.
- The Impeccable render scan needs a Chromium; it auto-detects the Playwright cache or a
  system browser, and degrades to a source-only scan when none is available.
- The A2UI profile targets official 1.0 with version-pinned official Python/npm packages.
  The previous self-implemented v0.9 wire kernel and renderer fallback have been removed;
  dependency drift is caught by lockfiles and CI policy checks.
- The default `memory` backend still uses in-process adapters; the opt-in `postgres`
  and `agentmem` backends need external services. agentmem graph support is a local
  RAG-backed projection, not a dedicated graph API.
- The `ops-screen/` 3D dashboard is a standalone coloured build; it is not part of the
  container image and runs on its own port (`LOOP_SCREEN_PORT`, default 4173).
