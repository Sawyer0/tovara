"""CLI for provisioning one single-tenant Tovara Sprite and connector bindings."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

from tovara_core.provisioning import (
    DEFAULT_SPRITE_HTTP_PORT,
    CommandRunner,
    ProvisioningCommandError,
    ProvisioningValidationError,
    ProvisionRequest,
    provision_store_sprite,
)


def _parse_connector_pair(raw_pair: str) -> tuple[str, str]:
    provider, separator, connector_id = raw_pair.partition("=")
    if separator == "" or not provider.strip() or not connector_id.strip():
        raise argparse.ArgumentTypeError(
            f"invalid --connector-id {raw_pair!r}; expected provider=connector_id"
        )
    return provider.strip(), connector_id.strip()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Provision a Tovara store Sprite and host-side connector bindings."
    )
    parser.add_argument("--store-slug", required=True, help="Lowercase store slug")
    parser.add_argument(
        "--connector-id",
        action="append",
        type=_parse_connector_pair,
        default=[],
        metavar="PROVIDER=ID",
        help="Fly Sprites Connector ID binding (repeatable for all required providers)",
    )
    parser.add_argument(
        "--bootstrap-base-url",
        default="https://sprites.app",
        help="Public base URL used to build the one-time bootstrap link",
    )
    parser.add_argument("--sprite-name", default=None, help="Override the derived sprite name")
    parser.add_argument(
        "--bootstrap-token",
        default=None,
        help="Optional one-time bootstrap token; generated when omitted",
    )
    parser.add_argument(
        "--http-port",
        type=int,
        default=DEFAULT_SPRITE_HTTP_PORT,
        help="HTTP port routed by the Sprite web service",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate inputs and print planned commands without running fly",
    )
    return parser


def _connector_map(pairs: Sequence[tuple[str, str]]) -> dict[str, str]:
    bindings: dict[str, str] = {}
    for provider, connector_id in pairs:
        normalized = provider.lower()
        if normalized in bindings:
            raise ProvisioningValidationError(f"duplicate connector provider: {provider!r}")
        bindings[normalized] = connector_id
    return bindings


def main(
    argv: Sequence[str] | None = None,
    *,
    runner: CommandRunner | None = None,
) -> int:
    parser = _build_parser()
    parsed = parser.parse_args(list(argv) if argv is not None else None)
    try:
        request = ProvisionRequest(
            store_slug=str(parsed.store_slug),
            connector_ids=_connector_map(parsed.connector_id),
            bootstrap_base_url=str(parsed.bootstrap_base_url),
            sprite_name=parsed.sprite_name,
            bootstrap_token=parsed.bootstrap_token,
            http_port=int(parsed.http_port),
            dry_run=bool(parsed.dry_run),
        )
        result = provision_store_sprite(request, runner=runner)
    except (ProvisioningValidationError, ProvisioningCommandError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, sort_keys=True), file=sys.stderr)
        return 1
    payload: dict[str, Any] = {"ok": True, **result.to_dict()}
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
