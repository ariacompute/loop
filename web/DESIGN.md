# Loop Web — Design System

This document is the front-end design contract for the Loop Security Agent Console.
It is consumed by [Impeccable](https://www.impeccable.style) (`npx impeccable detect`)
to recognize intentional choices and avoid flagging the deliberate brand / density
aesthetic as "AI slop". Keep it in sync with `tailwind.config.js` and `src/index.css`.

## Product posture

Loop is a **high-density security instrument console**, not a consumer landing page.
The surface packs auth state, A2A orchestration, the two-gate matrix, a live audit
stream and an A2UI render canvas into one viewport. That intent dictates:

- A dark, glassy control-room palette.
- A tight type scale (10–13px) so many parallel readouts fit without scrolling.
- Brand-cyan / indigo / violet accents and a soft glow on primary actions.
- Nested glass cards to group related subsystems.
- A blueprint grid only on the A2UI canvas surface.

## Tokens

### Color
- Ink (surfaces): `ink-950 #070B16`, `ink-900 #0B1020`, `ink-800 #111A2E`, `ink-700 #16223B`
- Brand (accents): `brand-cyan #22D3EE`, `brand-indigo #6366F1`, `brand-violet #8B5CF6`
- State: `state-ok #34D399`, `state-deny #F87171`, `state-warn #FBBF24`, `state-info #38BDF8`
- Muted text: `slate-400 #94A3B8` is the minimum-contrast secondary text on dark glass
  (was promoted from `slate-500` to meet WCAG AA 4.5:1 — see changelog below).

### Type
- Font: `Noto Sans` / `Noto Sans SC` (with `PingFang SC`, `system-ui` fallbacks).
  Deliberately **not** Inter/Roboto to avoid the generic generated-UI voice.
- Functional labels: 10–11px mono (`text-[10px]`, `text-[10.5px]`, `text-[11px]`).
- Body / readouts: 11.5–13px.
- The whole console floor is intentionally 10px for instrument labels; this is a
  conscious density decision, not an oversight.

### Shape & motion
- Radii: `rounded-xl` (cards), `rounded-lg` (buttons/fields), `rounded-full` (chips).
- Shadows: `shadow-glow` (brand-cyan glow on primary), `shadow-panel` (depth).
- Motion is opt-in and reduced-motion aware (`prefers-reduced-motion` + manual toggle).

## Intentional patterns (sanctioned by `.impeccable/config.json`)

| Impeccable rule | Why it is intentional here |
| --- | --- |
| `ai-color-palette` | Cyan/indigo/violet is the Loop brand, defined in `tailwind.config.js`. |
| `dark-glow` | `shadow-glow` highlights the single primary action per surface. |
| `codex-grid-background` | `.grid-bg` is reserved for the A2UI **canvas** (a blueprint surface). |
| `nested-cards` | Subsystems (gate matrix, audit rows) are grouped inside glass panels. |
| `tiny-text` / `undersized-ui-text` | High-density instrument labels, floor 10px by design. |
| `line-length` | Wide explanatory copy in a wide console panel is acceptable. |

## Changelog

- **Four-element card contrast (M27):** `FourElementCard` 的 `[step.source]` 标签由
  `slate-500` 改为 `slate-400`（实测 6.69:1）。控制台只在 AI 结论出现后才渲染该卡片，
  因此新增 `/fixture.html` 固定渲染目标，CI 的渲染扫描同时覆盖控制台与 fixture；
  该夹具仅由 dev server 提供，不进入生产构建（CI 断言 `dist/fixture.html` 不存在）；
  `LOOP_IMPECCABLE_STRICT=1` 让找不到 Chromium 的扫描失败而不是静默跳过。
- **Contrast fix (2026-11-29):** the completeness assessment found three canvas
  text nodes still using `text-slate-500` (#64748b) on `ink-700` (#16223B), i.e.
  3.32:1 with a live `low-contrast` advisory. Those three nodes (empty-state copy,
  "official v1.0" label, surface id row) are now `text-slate-400` (#94A3B8) for
  WCAG AA 4.5:1. The decorative icon keeps `slate-500` (non-text contrast floor).
  `scripts/impeccable.sh` now fails on any finding, including advisories, and the
  render scan runs in CI's e2e job so this class of drift cannot stay green.
- **A2UI v0.9 extended components:** Table uses a semantic `<table>` with sticky-style header
  and alternating row borders; Progress uses a gradient track with `role="progressbar"`;
  Badge/Tabs reuse existing state-color tokens and `role="tablist"/"tab"`. All new visuals reuse
  sanctioned brand/state tokens; no new color literals or ignore rules were required.
