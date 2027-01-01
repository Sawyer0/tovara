---
description: Tovara Remotion launch demo studio rules (Daylight Studio Kinetic palette, 2026 app UIs, two scoped @remotion/three accents, 200-LOC cap, safe zones, and QA gates).
---

# Tovara Video Studio Rules (`apps/video/`)

## Workspace, Line Limits & Git Boundaries
- Keep `apps/video/` completely decoupled from Python packages (`packages/tovara_core/`, `services/`).
- Keep exact `x.y.z` semver pins in `apps/video/package.json` (`remotion` + `@remotion/*` `4.0.552`, including `@remotion/three`, `react` & `react-dom` `19.1.1`, `zod` `4.6.7`, `typescript` `5.9.3`; zero `^`/`~` ranges; ban `@remotion/sfx`).
- Hard 200-line limit on every non-test `.ts` and `.tsx` file under `apps/video/src/` (target `<= 180` lines), enforced by `tests/test_architecture_rules.py`.
- Never `git add -f` ignored paths (`apps/video/out/`, `apps/video/node_modules/`, `.agents/`, `docs/`, `.cache/`, `.remotion/`). Never commit `.mp4` files.

## Brand Identity (Daylight Studio Kinetic)
- Base canvas `#FFFFFF` and warm paper `#FAF8F4`, subtle fill `#F3F0E9`, border `#E4E0D6`, ink `#111318`, muted ink `#555B66`, emerald accent `#059669` (`#047857` text on white).
- Beat color blocks: Coral `#FFF1F2`, Claude Sand `#F5F4EF`, Mint `#ECFDF5`, Sky `#EFF6FF`, Iris `#F5F3FF`, Pure White `#FFFFFF`.
- Local font only: `Plus Jakarta Sans` variable WOFF2 (`public/brand/fonts/plus-jakarta-sans-latin.woff2`) via `@remotion/fonts`.
- Authentic 2026 DOM/SVG app UIs (Instagram iOS, Claude Connectors Aug 2026, Shopify Polaris 2.0 Sept 2026, Slack Block Kit, Gorgias Helpdesk 2.0 May 2026, Klaviyo, Loop Returns).
- Scoped `@remotion/three` (`4.0.552`) accents only: Beat 1 burst (`0..42f`) and Beat 7 resolve (`0..90f` of Beat 7). Driven purely by `useCurrentFrame()` (never `useFrame()`), rendered with `--gl=swangle`.

## Copy & Product Accuracy
- Plain founder language on screen. Zero developer jargon (`SEP-3415`, `HUMAN_AGENT_TAKEOVER`, `session_epoch`, `0 API keys on Sprite`, `/actions/tok_9a`, raw MCP tool names).
- No `VIP90` or prompt-injection security scene.
- Parameterized end-card props in `src/schema.ts`: `ctaLabel` (`"Get early access"`), `ctaUrl` (`"tovara.app"`), `subCopy` (`"Works with any model FREE"`), `trialCopy` (`"or sign up for a 7-day free trial"`).

## Audio, Safe Zones & QA
- Local 48 kHz stereo WAVs only (`tovara-bright-pop.wav`, `pop.wav`, `click.wav`, `approve-chime.wav`, `order-ding.wav`, `whoosh.wav`, `soft-step.wav`). `AudioLayer` accepts `bedCue` for 1-file music swaps and renders `null` when `soundEnabled === false`.
- Safe zones: `16x9` `x: [120, 1800], y: [96, 984]`; `9x16` `x: [72, 936], y: [220, 1470]`.
- Single-owner timing in `src/data/beats.json`: `TovaraLaunch-16x9` and `TovaraLaunch-9x16` (`1200f`, `40s`, `30fps`), silent twins for both.
- Internal scene reveals animate over 10-12f to avoid mid-scene luma spikes (`diff >= 18`).
- Run `npm run verify:assets`, `npm run typecheck`, `npm run qa:timing`, `npm run qa:timing:check`, `npm run render:all`, `npm run qa:all`, and `uv run python scripts/run_tier1_gate.py`.
