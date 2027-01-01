# Tovara

Tovara is an appless Drop & Margin MCP agent for DTC apparel brands running on
Fly.io Sprites. It syncs a Shopify catalog read-only, sizes Instagram comments
and DMs with grounded garment measurements, enforces a deterministic policy gate
before any Meta reply exits, and attributes orders and refunds back to the
original sizing conversation.

## Architecture

- **Single-tenant Sprite:** one store per Sprite (`store_config.id = 1`) with a
  local SQLite WAL database in `DATA_DIR/tovara.sqlite`. No cross-merchant data
  aggregation or model training.
- **Zero-secret gateway egress:** the Sprite never stores or reads third-party
  API keys. Every Shopify, Meta, Slack, Stripe, Resend, and OpenAI-compatible
  LLM call goes through the Fly Sprites Connector Gateway
  (`http://sprite.internal/v1/gateway/<provider>/<connection_id>/<path>`).
- **Zero-secret inbound webhooks:** `POST /webhooks/{source}/{ingress_token}`
  verifies `SHA-256(ingress_token)` in constant time, extracts only resource
  IDs, and fetches canonical state outward through the gateway before applying
  changes. Forged payload fields such as totals, text, or prices are ignored.
- **LLM-free core server:** `packages/tovara_core/` and `services/mcp_api/`
  execute zero LLM calls. Turnkey LLM decisions live only in
  `services/turnkey_client/` when `plan_tier == "paid_turnkey"`.
- **Deterministic policy gate:** `packages/tovara_core/dispatch/policy_gate.py`
  checks the kill switch, plan cap, `session_epoch`, reply length, banned
  promo/refund/cancel promises, reply windows, approved size-table grounding
  within `0.2 cm`, live stock, Meta comment pacing, and an atomic SQLite
  `awaiting_agent -> dispatching` claim before one outbound Meta attempt.
  Post-connect `5xx` or timeouts transition to `uncertain_escalated` with zero
  retries.
- **Durable outbox and event-driven wake:** debounce timers, fetch-back jobs,
  dead-man failover checks, weekly X-Ray runs, and SEP-3415 webhook deliveries
  are persisted in SQLite and drained by `OutboxRunner` with Sprites task holds
  and `/.sprite/api.sock`.
- **Event contract:** the server exposes the official upstream SEP-3415
  (`io.modelcontextprotocol/events`) extension with `events/list`,
  `events/subscribe` (signed verification handshake + HMAC deliveries),
  stateless `events/poll`, and `events/unsubscribe`. Events:
  `drop.product_detected`, `ig.sizing_inquiry_received`,
  `xray.alert_triggered`, and `billing.cap_or_failover_triggered`.

## MCP Tools

`POST /mcp` is protected by a hashed Bearer token and exposes seven tools:

1. `sync_shopify_store(lookback_days: int = 90)` — syncs catalog, inventory,
   and orders read-only, auto-extracts `draft_parsed` size tables, and emits
   `drop.product_detected`.
2. `run_margin_xray(refresh_sync: bool = False, emit_alert: bool = False)` —
   runs `size_curve_cash_trap`, `bracketing_and_fake_vips`,
   `bad_fit_high_refund_skus`, and `stalled_chargeback_exposure`.
3. `extract_product_size_table(product_id, raw_techpack_text?, ig_media_ids?)`
   — parses HTML, metafields, or techpack text into canonical `cm` measurements.
4. `approve_drop_size_table(size_table_id, confirm_arm_live_ig, ...)` — promotes
   a table to `approved` and arms live Instagram replies.
5. `send_ig_sizing_reply(inquiry_id, idempotency_key, recommended_size,
   variant_id, cited_measurements_cm, reply_text)` — policy-gated single reply
   with `/cart/<variant>:1?attributes[_agent_ref]=<token>&utm_source=tovara_ig`.
6. `escalate_ig_inquiry(inquiry_id, reason, summary)` — persists escalation and
   notifies the founder via Slack and/or Resend.
7. `set_outbound_pause(paused, reason)` — asymmetric kill switch that increments
   `session_epoch` on pause.

## Quickstart and Configuration

```bash
uv sync
uv run pytest
uv run python scripts/run_tier1_gate.py
```

Runtime configuration is loaded from `config/defaults.yaml` and overridden by
environment variables read only in `packages/tovara_core/settings.py`. See
`.env.example` for local names: `APP_ENV`, `DATA_DIR`, `GATEWAY_BASE_URL`,
`SPRITE_TASK_SOCKET_PATH`, API version fields, `BOOTSTRAP_TOKEN`,
`PUBLIC_BASE_URL` (must use `https://` outside `APP_ENV=local`),
`STRIPE_PRICE_IDS` (JSON mapping `paid_high_volume` and `paid_turnkey` to Stripe
Price IDs), and `CONNECTOR_IDS` (JSON mapping each logical service to its Fly
Sprites Connector binding). Flat service-to-ID entries remain supported. Use
structured bindings when multiple services share Fly's `custom_api` provider:

```json
{"shopify":"conn_shop","stripe":{"provider":"custom_api","connection_id":"conn_stripe_custom"},"meta":{"provider":"custom_api","connection_id":"conn_meta_custom"}}
```

Never place
third-party credentials (`SHOPIFY_ACCESS_TOKEN`, `META_ACCESS_TOKEN`,
`SLACK_BOT_TOKEN`, `STRIPE_SECRET_KEY`, `RESEND_API_KEY`, `OPENAI_API_KEY`, or
`SPRITES_TOKEN`) inside the Sprite runtime.

Run `uvicorn scripts.run_sprite_server:create_live_sprite_app --factory` to
compose the live FastAPI app with the paid-tier Turnkey consumer. The underlying
`services.mcp_api.main.create_sprite_app()` composes the MCP server, webhook
hint ingress, `/connect`, `/actions/{token}`, `/status`, and outbox runner.
`services.mock_meta.main.create_mock_meta_app()` provides the Graph API v22.0
sandbox used behind a real Custom HTTP Connector URL.

Optional Phase 6 connector bindings support Gorgias escalation tickets and
human-takeover checks, Klaviyo outbox events, and read-only structured return
reason sync from Loop Returns or Redo. Add `gorgias`, `klaviyo`,
`loop_returns`, or `redo` Connector IDs to `CONNECTOR_IDS` when those services
are configured; none are required for the core Sprite provision.

## Connect and Action Links

- `GET /connect` renders the bootstrap login form when unauthenticated (query
  tokens such as `?bootstrap_token=...` are ignored with `401`).
  `POST /connect/claim` atomically claims the one-time bootstrap token once
  (`store_config.bootstrap_claimed = 1`, returning `409` on replay) into an
  `HttpOnly; Secure; SameSite=Lax` `__Host-tovara_admin` cookie
  (`tovara_admin_dev` only when `APP_ENV=local`) and renders connector health,
  MCP token rotation, kill switch, allowlisted Stripe upgrade
  (`paid_high_volume`, `paid_turnkey`), and simulated drop controls.
- `POST /connect/rotate-mcp-token`, `POST /connect/pause`,
  `POST /connect/upgrade`, and `POST /connect/trigger-drop` require the admin
  cookie. `POST /connect/upgrade` derives return URLs strictly from
  `PUBLIC_BASE_URL` and validates the Stripe Checkout URL scheme before
  rendering. `POST /connect/trigger-drop` seeds a comment through the `meta`
  Connector sandbox endpoint and enqueues a `meta_fetch_verify` outbox job.
- `GET /actions/{token}` is a read-only preview rendered for link unfurlers and
  never mutates state. `POST /actions/{token}` atomically consumes the
  single-use token and executes `approve_size_table`, `pause_outbound`, or
  `upgrade_turnkey` inside one SQLite transaction (rolling back token
  consumption if the target mutation fails).
- All `/connect` and `/actions/{token}` HTML escapes dynamic values and sends
  `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`, and
  `Content-Security-Policy: default-src 'self'; style-src 'self'; frame-ancestors 'none'`.

## Drop Day Demo

```bash
uv run python -m scripts.demo_drop_day
```

The demo runs entirely in-process with no real network calls against
`create_sprite_app` and `create_mock_meta_app`, bridging the gateway URL to the
mock Meta ASGI app and scripted Shopify/LLM responses. It verifies Shopify sync
and draft size-table extraction, all four X-Ray checks, `/actions/{token}`
preview/redeem approval, the BYO-AI SEP-3415 webhook fetch-back and `/cart`
reply, the Turnkey autopilot reply and `/actions/` notifications, 72-hour refund
clawback attribution, and prompt-injection rejection with zero secret leakage.
It exits `0` only when every step passes.

## Host-Side Provisioning CLI

```bash
uv run python -m scripts.provision_store_sprite \
  --store-slug demo-store \
  --connector-id shopify=conn_shopify \
  --connector-id meta=conn_meta \
  --connector-id slack=conn_slack \
  --connector-id stripe=conn_stripe \
  --connector-id resend=conn_resend \
  --connector-id llm=conn_llm \
  --bootstrap-base-url https://sprites.app \
  --dry-run
```

`--dry-run` validates inputs and prints the planned commands without invoking
`fly`. Without it, the reusable provisioner in
`packages/tovara_core/provisioning/` runs `fly sprites create`,
`sprite-env services create web` (via `fly sprites exec`), and
`fly sprites config update ... --url-auth public`, then prints the host-side
connector binding JSON, sprite name, and one-time bootstrap URL/token hint.
Connector IDs are validated as Fly Connector IDs; third-party secret values and
unknown providers are rejected. The CLI prints JSON and exits `0` on success or
`1` on validation/command failure.

## Evaluation Suite

The Tier-1 gate runs Ruff formatting/linting, strict Pyright, and the full
pytest suite, including `evals/` contract, token-budget, and offline behavioral
red-team scenarios:

```bash
uv run python scripts/run_tier1_gate.py
```

`evals/tovara-mcp-tools.json` locks the seven MCP tool schemas and four
SEP-3415 event definitions; `evals/mcp_tool_matrix.py`,
`evals/token_budget.py`, and `evals/turnkey_eval_runner.py` run deterministically
offline.
