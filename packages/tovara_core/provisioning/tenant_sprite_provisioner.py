"""Reusable host-side provisioner for Tovara Sprite instances and connectors."""

from __future__ import annotations

import json
import re
import secrets
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlparse

DEFAULT_SPRITE_HTTP_PORT = 8080
REQUIRED_PROVIDERS = ("shopify", "meta", "slack", "stripe", "resend", "llm")
OPTIONAL_PROVIDERS = ("gorgias", "klaviyo", "loop_returns", "redo")
_SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}[a-z0-9]$")
_SPRITE_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,61}[a-z0-9]$")
_CONNECTOR_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_BOOTSTRAP_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{8,256}$")
_SECRET_PREFIXES = ("shpat_", "shpca_", "shppa_", "xoxb-", "xoxp-", "sk_live_") + (
    "sk_test_",
    "rk_live_",
    "re_",
    "ghp_",
    "github_pat_",
)


class ProvisioningValidationError(ValueError):
    """Raised when provisioning inputs violate slug, connector, or secret rules."""


class ProvisioningCommandError(RuntimeError):
    """Raised when a provisioning command exits with a non-zero status."""

    def __init__(self, argv: tuple[str, ...], result: CommandResult) -> None:
        self.argv = argv
        self.result = result
        detail = result.stderr.strip() or result.stdout.strip() or "command failed"
        super().__init__(f"{' '.join(argv)} exited with {result.returncode}: {detail}")


@dataclass(frozen=True)
class CommandResult:
    """Captured result of one injected host command runner invocation."""

    argv: tuple[str, ...]
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


CommandRunner = Callable[[Sequence[str]], CommandResult]


@dataclass(frozen=True)
class ProvisionRequest:
    """Validated inputs for creating a single-tenant store Sprite."""

    store_slug: str
    connector_ids: Mapping[str, str]
    bootstrap_base_url: str = "https://sprites.app"
    sprite_name: str | None = None
    bootstrap_token: str | None = None
    http_port: int = DEFAULT_SPRITE_HTTP_PORT
    dry_run: bool = False


@dataclass(frozen=True)
class ProvisionResult:
    """Structured output returned by the host-side Sprite provisioner."""

    sprite_name: str
    commands_executed: list[tuple[str, ...]]
    planned_commands: list[tuple[str, ...]]
    connector_bindings: dict[str, str]
    bootstrap_url: str
    bootstrap_token_hint: str
    dry_run: bool = False

    @property
    def commands(self) -> list[tuple[str, ...]]:
        return list(self.planned_commands)

    @property
    def connector_ids_json(self) -> str:
        return json.dumps(self.connector_bindings, sort_keys=True, separators=(",", ":"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "sprite_name": self.sprite_name,
            "commands_executed": [list(command) for command in self.commands_executed],
            "planned_commands": [list(command) for command in self.planned_commands],
            "connector_bindings": dict(self.connector_bindings),
            "connector_ids_json": self.connector_ids_json,
            "bootstrap_url": self.bootstrap_url,
            "bootstrap_token_hint": self.bootstrap_token_hint,
            "dry_run": self.dry_run,
        }


def _normalize_slug(store_slug: object) -> str:
    if not isinstance(store_slug, str):
        raise ProvisioningValidationError("store_slug must be a string")
    normalized = store_slug.strip().lower()
    if not _SLUG_PATTERN.match(normalized) or "--" in normalized:
        raise ProvisioningValidationError(
            "store_slug must be 2-32 lowercase letters/digits with single hyphens"
        )
    return normalized


def _validate_sprite_name(sprite_name: str) -> str:
    normalized = sprite_name.strip().lower()
    if not _SPRITE_NAME_PATTERN.match(normalized) or "--" in normalized:
        raise ProvisioningValidationError("sprite_name contains unsupported characters")
    return normalized


def _validate_secret_absence(provider: str, value: str) -> None:
    lowered = value.lower()
    if any(lowered.startswith(prefix) for prefix in _SECRET_PREFIXES) or "secret" in lowered:
        raise ProvisioningValidationError(
            f"connector id for {provider!r} looks like a third-party secret; "
            "pass the Fly Connector ID only"
        )


def _normalize_connector_ids(connector_ids: object) -> dict[str, str]:
    if not isinstance(connector_ids, Mapping):
        raise ProvisioningValidationError("connector_ids must be a provider mapping")
    mapping = cast(Mapping[object, object], connector_ids)
    normalized: dict[str, str] = {}
    for raw_provider, raw_value in mapping.items():
        if not isinstance(raw_provider, str) or not isinstance(raw_value, str):
            raise ProvisioningValidationError("connector ids must map string providers to ids")
        provider = raw_provider.strip().lower()
        if provider not in REQUIRED_PROVIDERS + OPTIONAL_PROVIDERS:
            raise ProvisioningValidationError(f"unsupported connector provider: {raw_provider!r}")
        if provider in normalized:
            raise ProvisioningValidationError(f"duplicate connector provider: {provider!r}")
        value = raw_value.strip()
        if not value or not _CONNECTOR_ID_PATTERN.match(value):
            raise ProvisioningValidationError(
                f"connector id for {provider!r} must be a non-empty Fly Connector ID"
            )
        _validate_secret_absence(provider, value)
        normalized[provider] = value
    missing = [provider for provider in REQUIRED_PROVIDERS if provider not in normalized]
    if missing:
        raise ProvisioningValidationError(
            f"missing connector ids for providers: {', '.join(missing)}"
        )
    return normalized


def _validate_base_url(base_url: str) -> str:
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ProvisioningValidationError("bootstrap_base_url must be an http(s) URL")
    return base_url.strip().rstrip("/")


def _normalize_bootstrap_token(token: str | None) -> str:
    if token is None:
        return f"boot_{secrets.token_urlsafe(24)}"
    cleaned = token.strip()
    if not _BOOTSTRAP_TOKEN_PATTERN.match(cleaned):
        raise ProvisioningValidationError("bootstrap_token must be 8-256 URL-safe characters")
    return cleaned


def _validate_port(http_port: int) -> int:
    if isinstance(http_port, bool) or http_port < 1 or http_port > 65535:
        raise ProvisioningValidationError("http_port must be between 1 and 65535")
    return http_port


def _build_commands(sprite_name: str, http_port: int) -> list[tuple[str, ...]]:
    return [
        ("fly", "sprites", "create", sprite_name, "--skip-console"),
        (
            "fly",
            "sprites",
            "exec",
            "-s",
            sprite_name,
            "--",
            "sprite-env",
            "services",
            "create",
            "web",
            "--http-port",
            str(http_port),
            "--no-stream",
        ),
        ("fly", "sprites", "config", "update", sprite_name, "--url-auth", "public"),
    ]


def subprocess_runner(argv: Sequence[str]) -> CommandResult:
    """Run one provisioning command with ``subprocess.run`` capturing output."""
    command = tuple(str(part) for part in argv)
    completed = subprocess.run(list(command), check=False, capture_output=True, text=True)
    return CommandResult(
        argv=command,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def provision_store_sprite(
    request: ProvisionRequest,
    *,
    runner: CommandRunner | None = None,
) -> ProvisionResult:
    """Validate inputs, execute Sprite provisioning commands, and return bindings."""
    slug = _normalize_slug(request.store_slug)
    sprite_name = (
        _validate_sprite_name(request.sprite_name)
        if request.sprite_name is not None
        else f"tovara-{slug}"
    )
    connector_ids = _normalize_connector_ids(request.connector_ids)
    base_url = _validate_base_url(request.bootstrap_base_url)
    http_port = _validate_port(request.http_port)
    bootstrap_token = _normalize_bootstrap_token(request.bootstrap_token)
    commands = _build_commands(sprite_name, http_port)
    executed: list[tuple[str, ...]] = []
    if not request.dry_run:
        active_runner: CommandRunner = runner if runner is not None else subprocess_runner
        for argv in commands:
            result = active_runner(argv)
            if result.returncode != 0:
                raise ProvisioningCommandError(argv, result)
            executed.append(tuple(result.argv) if result.argv else argv)
    bootstrap_url = f"{base_url}/connect"
    masked = f"{bootstrap_token[:5]}...{bootstrap_token[-4:]}"
    hint = f"One-time bootstrap token ({masked}); claim at {bootstrap_url} (POST /connect/claim)"
    return ProvisionResult(
        sprite_name=sprite_name,
        commands_executed=executed,
        planned_commands=commands,
        connector_bindings=connector_ids,
        bootstrap_url=bootstrap_url,
        bootstrap_token_hint=hint,
        dry_run=request.dry_run,
    )
