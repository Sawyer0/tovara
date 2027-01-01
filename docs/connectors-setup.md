# Fly Sprites Connector Setup

Tovara sends all third-party requests through `GATEWAY_BASE_URL`. Provider credentials live strictly inside Fly Sprites Connectors and never inside the Sprite environment. Each logical service maps to a Fly connection ID in `CONNECTOR_IDS`. Use a structured binding (`{"provider": "custom_api", "connection_id": "..."}`) whenever a service uses a Fly Custom API connector.

Never place provider `Authorization` or API-key headers in Tovara config or code. Configure each upstream base URL at the origin root shown below so adapter paths do not duplicate version prefixes.

## Providers

| Service | Upstream base URL | Authentication in Fly connector | Minimum access needed & official docs |
| --- | --- | --- | --- |
| Shopify | `https://{shop}.myshopify.com/` | `X-Shopify-Access-Token: shpat_…` | Read-only Admin GraphQL (`POST /admin/api/{version}/graphql.json`): `read_products`, `read_inventory`, `read_orders` (optional `read_all_orders`). Zero write scopes. [Shopify Admin GraphQL](https://shopify.dev/docs/api/admin-graphql), [Access scopes](https://shopify.dev/docs/api/usage/access-scopes) |
| Meta / Instagram | `https://graph.instagram.com/` (or `https://graph.facebook.com/`) | `Authorization: Bearer …` | Instagram professional account permissions: `instagram_basic`, `instagram_manage_comments`, `instagram_manage_messages` (plus `pages_show_list`, `pages_manage_metadata` when using Page-linked routes). [Instagram Messaging](https://developers.facebook.com/docs/messenger-platform/instagram/) |
| Slack | `https://slack.com/api/` | `Authorization: Bearer xoxb-…` | `chat:write` for founder notifications; `POST auth.test` verifies token validity. [Slack Web API](https://docs.slack.dev/apis/web-api/) |
| Stripe | `https://api.stripe.com/` | `Authorization: Bearer sk_test_…` (or HTTP Basic auth with key as username and empty password); use a Test Mode key in staging/testing | Checkout session creation and retrieval (`v1/checkout/sessions`) plus `GET v1/balance` for the live Test Mode guard (`livemode: false`). Use a Fly `custom_api` connector for Checkout POST support. [Stripe API keys](https://docs.stripe.com/keys) |
| Resend | `https://api.resend.com/` | `Authorization: Bearer re_…` | Sending access for `POST /emails`; optional live probe calls read-only `GET /domains`. [Resend API keys](https://resend.com/docs/dashboard/api-keys/permissions), [Email API](https://resend.com/docs/api-reference/emails/send-email) |
| OpenAI-compatible LLM | `https://api.openai.com/v1/` (or `https://openrouter.ai/api/v1/`) | `Authorization: Bearer …` | Access to the configured chat-completion model (`POST /chat/completions`); live probe reads `GET /models` (`$0` token spend). Only `services/turnkey_client/` calls this connector. [OpenAI Auth](https://platform.openai.com/docs/api-reference/authentication) |
| Gorgias | `https://{domain}.gorgias.com/` | HTTP Basic auth (`email:api_key`) or OAuth `Authorization: Bearer …` | Ticket read (`GET /api/tickets`) and ticket create (`POST /api/tickets`) for takeover checks and escalations. [Gorgias REST API](https://developers.gorgias.com/reference/introduction) |
| Klaviyo | `https://a.klaviyo.com/` | `Authorization: Klaviyo-API-Key pk_…` | `metrics:read` for live probe (`GET /api/metrics/?page[size]=1`); `profiles:write`, `lists:write`, and `events:write` for X-Ray sync. Requests send `revision`, `accept: application/vnd.api+json`, and `content-type: application/vnd.api+json`. [Klaviyo Auth](https://developers.klaviyo.com/en/docs/authenticate_), [Scopes](https://developers.klaviyo.com/en/docs/scopes) |
| Loop Returns | `https://api.loopreturns.com/` | `X-Authorization: <api-key>` | Read-only `Returns` scope for `GET /api/v1/warehouse/return/list` with `paginate=true`, `pageSize`, and `<= 120`-day `from`/`to` range. [Detailed returns list](https://docs.loopreturns.com/api-reference/latest/return-data/detailed-returns-list) |
| Redo | `https://api.getredo.com/` | `Authorization: Bearer <api-key>` | Read-only `returns_read` scope for `GET /v2.2/stores/{storeId}/returns`. Requires `REDO_STORE_ID`. [Redo API reference](https://developers.redo.com/api-reference) |

## Sprite Environment Bindings

Configure `CONNECTOR_IDS` with Fly connection IDs only (never raw API keys):

```json
{
  "shopify": {"provider": "custom_api", "connection_id": "conn_shopify"},
  "meta": {"provider": "custom_api", "connection_id": "conn_meta"},
  "slack": {"provider": "custom_api", "connection_id": "conn_slack"},
  "stripe": {"provider": "custom_api", "connection_id": "conn_stripe_test"},
  "resend": {"provider": "custom_api", "connection_id": "conn_resend"},
  "llm": {"provider": "custom_api", "connection_id": "conn_llm"},
  "gorgias": {"provider": "custom_api", "connection_id": "conn_gorgias"},
  "klaviyo": {"provider": "custom_api", "connection_id": "conn_klaviyo"},
  "loop_returns": {"provider": "custom_api", "connection_id": "conn_loop_returns"},
  "redo": {"provider": "custom_api", "connection_id": "conn_redo"}
}
```

Core connectors are `shopify`, `meta`, `slack`, `stripe`, `resend`, and `llm`. Optional commerce destination connectors are `gorgias`, `klaviyo`, `loop_returns`, and `redo` (Redo also requires `REDO_STORE_ID`).

## Live Verification

Default `uv run pytest` and `uv run python scripts/run_tier1_gate.py` exclude `@pytest.mark.live` so offline CI makes zero external calls and incurs zero cost.

Because Fly Sprites Gateway authenticates requests by Sprite network identity, run live connector probes from inside your Fly Sprite (for example, `tovara-prod`):

```bash
flyctl sprites exec -s tovara-prod -- sh -c '
  cd /home/sprite && \
  GATEWAY_BASE_URL=https://api.sprites.dev/v1/gateway \
  CONNECTOR_IDS="$CONNECTOR_IDS" \
  STRIPE_PRICE_ID="$STRIPE_PRICE_ID" \
  uv run pytest -m live -v
'
```

Unbound providers skip cleanly. Stripe requires a Test Mode connector (`livemode: false`), verifies `GET v1/balance`, and when `STRIPE_PRICE_ID` is configured verifies a subscription Checkout Session create + fetch round-trip (`status: open`, `mode: subscription`).
