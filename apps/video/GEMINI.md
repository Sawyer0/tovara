---
description: Tovara Remotion Hack-mas demo/explainer studio guardrails (Atelier Nocturne brand system, Tovi mascot, audio, 200-LOC cap, safe zones, and QA gates) for apps/video/.
---

# Tovara Video Studio Rules (`apps/video/`)

## Workspace, Line Limits & Git Boundaries
- Keep `apps/video/` completely decoupled from the Python FastAPI/FastMCP packages (`packages/tovara_core/`, `services/`).
- Keep **exact semver version pins** in `apps/video/package.json` (`remotion` + `@remotion/*` `4.0.552`, `react` & `react-dom` `19.1.1`, `zod` `4.6.7`, `typescript` `5.9.3`; zero `^`/`~` ranges; never TypeScript 7.x).
- **Hard 200-line file limit:** Every non-test `.ts` and `.tsx` file under `apps/video/src/` MUST be **<= 200 lines** (enforced by `tests/test_architecture_rules.py`). Split scene views and UI cards into focused modules (`<= 180` lines) rather than packing multiple cards into one file.
- Never `git add -f` ignored paths (`apps/video/out/`, `apps/video/node_modules/`, `.agents/`, `docs/`, `openspec/`, `AGENTS.md`, `.cache/`, `.remotion/`). Never commit rendered `.mp4` files.
- Load `.agents/skills/remotion-best-practices/SKILL.md`, `.agents/skills/remotion-saas/SKILL.md`, `.agents/skills/remotion-markup/SKILL.md`, and `.agents/skills/remotion-render/SKILL.md` before authoring compositions.

## Brand Identity ("Atelier Nocturne") & Pre-Staged Assets
- **Palette (`src/theme.ts`):**
  - Dark ("Nocturne Sprite", default): `bg: "#0D0F14"`, `surface: "#151922"`, `surfaceSubtle: "#1E2431"`, `line: "#2B3345"`, `ink: "#F6F3EC"`, `inkMuted: "#A3ACB9"`, `accent: "#10B981"` (Recovered Net-Margin Emerald), `accentSoft: "#102A22"`, `statusWarn: "#F59E0B"` (Cash-Trap / Margin Leak Amber), `statusDanger: "#EF4444"` (Prompt Injection / Chargeback Block).
  - Light ("Atelier Ivory"): `bg: "#F6F3EC"`, `surface: "#FFFFFF"`, `surfaceSubtle: "#ECE7DC"`, `line: "#DDD6C7"`, `ink: "#14171F"`, `inkMuted: "#5A6272"`, `accent: "#0D8A63"`, `accentSoft: "#E3F5EE"`, `statusWarn: "#B45309"`, `statusDanger: "#B91C1C"`.
- **Typography:** Local `Plus Jakarta Sans` variable WOFF2 (`public/brand/fonts/plus-jakarta-sans-latin.woff2`) loaded once via `src/lib/fonts.ts` (`@remotion/fonts`). Never fetch Google Fonts or remote CDNs.
- **Mascot ("Tovi" the Tailor Lynx — `public/brand/mascot/`):**
  - `brand/mascot/tovi-tailor.png` (`1024x1024` RGB): Tovi in obsidian atelier vest with glowing emerald measuring tape and Sprite lapel pin (use for Drop Day, Turnkey, Margin X-Ray, and End Card CTA).
  - `brand/mascot/tovi-alert.png` (`1024x1024` RGB): Tovi holding the glowing emerald security shield deflecting an amber warning spark (use for `ShortZeroSecretShield` prompt-injection defense).
  - Never overwrite or synthetically alter pre-staged PNGs in `public/brand/` or `public/generated/`.
- **Continuity & Scene Plates (`public/generated/`):**
  - `generated/atelier-drop-rack-16x9.png` (`1344x756` RGB) & `generated/atelier-drop-rack-9x16.png` (`756x1344` RGB): Dark atelier garment rack with charcoal, bone ivory, and forest emerald boxy hoodies.
  - `generated/sprite-vault-network-16x9.png` (`1344x756` RGB): Zero-secret isolated Fly.io Sprite micro-VM capsule routing emerald conduits through the Sprites Connector gateway ring.

## Product & Technical Accuracy Guardrails (No False Claims)
- **Zero secrets on the Sprite:** Show outbound calls exiting through `http://sprite.internal/v1/gateway/<provider>/<connection_id>/...` (Shopify `2026-10`, Meta Graph `v22.0`, Slack, Stripe, Resend, LLM). Never display fake raw API keys as stored on the Sprite (`0 API keys on Sprite`).
- **Read-only Shopify & deterministic policy gate:** Tovara never performs Shopify Admin write mutations. Replies link to `/cart/12345:1?attributes[_agent_ref]=attr_...` after `policy_gate` verifies `0.2 cm` measurement grounding (`L: chest 61.0 cm`), `available_qty > 0`, zero promo/discount promises (`VIP90` blocked), and `session_epoch` match.
- **Two operating tiers on one SEP-3415 core:**
  - `free_byo_ai`: Founder's own Claude / ChatGPT / OpenCode subscribes via MCP `io.modelcontextprotocol/events` (`SEP-3415`), `0` Sprite LLM calls.
  - `paid_turnkey`: Appless Slack Block Kit + Email autopilot (`max_steps = 2` via `llm` Connector) with unfurler-safe `GET` preview / `POST` redeem `/actions/{token}` 1-click size-table approval and `180s` dead-man SLA.
- **4 Deterministic Margin X-Ray Checks (`ProvenanceEnvelope`):** `size_curve_cash_trap`, `bracketing_and_fake_vips`, `bad_fit_high_refund_skus`, `stalled_chargeback_exposure`, plus `72h` refund-clawback attribution (`$120.00` gross - `$45.00` refund = `$75.00` net).
- **Parameterized CTA (`VideoProps`):** Every end card uses `ctaLabel`, `subCopy`, and `ctaUrl` from `VideoPropsSchema` (`"Deploy on Fly Sprites"`, `"Free BYO-AI MCP · Zero secrets on the Sprite"`, `"github.com/Sawyer0/tovara"`). Avoid stray em-dashes in rendered UI copy.

## Audio, Safe Zones, Motion & Verification Gates
- **Offline `$0` audio only:** Never install `@remotion/sfx` or reference remote URLs / `ding.wav`. Use only local `48 kHz` stereo WAVs in `public/audio/` (`tovi-drop-pulse.wav`, `click.wav`, `pop.wav`, `whoosh.wav`, `switch.wav`, `page-turn.wav`, `calm-chime.wav`, `soft-swell.wav`) via `@remotion/media` `<Audio>` gated by `soundEnabled` (when `soundEnabled === false`, render `0` audio elements).
- **Safe zones:** `16:9` `x: [120, 1800], y: [96, 984]`; `9:16` `x: [72, 936], y: [220, 1470]`.
- **8 Required Compositions (`30fps`, hyphen IDs only):**
  - `DropDayFlagship-16x9`, `DropDayFlagship-9x16` (`900` frames / `30s`)
  - `TurnkeySlackAutopilot-16x9`, `TurnkeySlackAutopilot-9x16` (`900` frames / `30s`)
  - `ShortZeroSecretShield-16x9`, `ShortZeroSecretShield-9x16` (`450` frames / `15s`)
  - `ShortMarginXray-16x9`, `ShortMarginXray-9x16` (`450` frames / `15s`)
  - Each scenario file (`src/compositions/s30/*.tsx`, `src/compositions/s15/*.tsx`) MUST export or declare a top-level `*_SFX` or `AUDIO_EVENTS` array of `{ cue, atFrame, volume?, name? }` literals (`atFrame` using integers or `S0.masterStart + offset`) so `npm run qa:timing` extracts and validates every SFX cue.
- **Continuous editorial motion:** Use `<Stage>` subtle linear scale/drift (`1.00 -> 1.04`) across every scene so `qa:motion` records zero dead freezes (`longestFlatRunBeforeEndHold <= 45`) and zero mid-scene luma spikes.
- **Verification before PR:** Run `npm run verify:assets`, `npm run typecheck`, `npm run qa:timing`, `npm run render:all`, `npm run qa:all` (`out/qa/audit-report.json` `status: "PASS"`), and `uv run python scripts/run_tier1_gate.py` at the repo root.
