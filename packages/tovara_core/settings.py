"""Single-source Tovara configuration loaded from YAML and runtime overrides."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any, Literal, Self, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from tovara_core.settings_connectors import (
    normalize_connector_config,
    parse_connector_bindings_json,
    parse_connector_json,
)
from tovara_core.settings_urls import validate_public_https_url as _validate_public_https_url

_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "defaults.yaml"
validate_public_https_url = _validate_public_https_url

_INT_FIELDS = frozenset(
    {
        "dm_debounce_ms",
        "max_debounce_ms",
        "agent_reply_sla_seconds",
        "failover_alert_cooldown_seconds",
        "monthly_reply_cap_default",
        "min_alert_leak_cents",
        "bad_fit_min_units",
        "post_drop_age_days",
        "scan_stall_days",
        "promised_ship_days_default",
        "two_way_ship_cost_cents_default",
        "attribution_window_hours",
        "meta_comment_hourly_cap",
        "returns_sync_page_limit",
    }
)
_FLOAT_FIELDS = frozenset(
    {
        "bad_fit_multiplier",
        "meta_read_rps",
        "shopify_cost_floor_ratio",
        "gorgias_takeover_timeout_seconds",
    }
)


class ConnectorBinding(BaseModel):
    """Gateway provider and connection ID for one logical integration."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1)
    connection_id: str = Field(min_length=1)

    @model_validator(mode="after")
    def _trim_values(self) -> Self:
        if not self.provider.strip():
            raise ValueError("connector provider must be non-empty")
        if not self.connection_id.strip():
            raise ValueError("connector connection_id must be non-empty")
        self.provider = self.provider.strip()
        self.connection_id = self.connection_id.strip()
        return self


class TovaraSettings(BaseModel):
    """Validated Tovara runtime configuration."""

    model_config = ConfigDict(extra="forbid")

    app_env: Literal["local", "staging", "production"] = "local"
    data_dir: Path = Path("./data")
    gateway_base_url: str = "http://sprite.internal/v1/gateway"
    sprite_task_socket_path: Path = Path("/.sprite/api.sock")
    shopify_api_version: str = "2026-10"
    meta_graph_api_version: str = "v22.0"
    klaviyo_api_revision: str = "2024-10-15"
    klaviyo_fake_vip_list_id: str | None = None
    gorgias_takeover_timeout_seconds: float = Field(default=5.0, gt=0)
    returns_sync_page_limit: int = Field(default=10, ge=1)
    redo_store_id: str | None = None
    dm_debounce_ms: int = Field(default=3000, gt=0)
    max_debounce_ms: int = Field(default=12000, gt=0)
    agent_reply_sla_seconds: int = Field(default=180, gt=0)
    failover_alert_cooldown_seconds: int = Field(default=1800, gt=0)
    monthly_reply_cap_default: int = Field(default=25, ge=0)
    min_alert_leak_cents: int = Field(default=50000, ge=0)
    bad_fit_min_units: int = Field(default=20, ge=1)
    bad_fit_multiplier: float = Field(default=1.5, gt=0)
    post_drop_age_days: int = Field(default=30, ge=0)
    scan_stall_days: int = Field(default=5, ge=0)
    promised_ship_days_default: int = Field(default=5, ge=0)
    two_way_ship_cost_cents_default: int = Field(default=1200, ge=0)
    attribution_window_hours: int = Field(default=72, gt=0)
    meta_comment_hourly_cap: int = Field(default=700, gt=0)
    meta_read_rps: float = Field(default=1.8, gt=0)
    shopify_cost_floor_ratio: float = Field(default=0.2, gt=0, le=1)
    bootstrap_token: str | None = None
    connector_ids: dict[str, str] = Field(default_factory=dict)
    connector_bindings: dict[str, ConnectorBinding] = Field(default_factory=dict)
    stripe_provider: str = "stripe"
    stripe_price_id: str | None = None
    public_base_url: str = "http://localhost:8080"
    stripe_price_ids: dict[str, str] = Field(
        default_factory=lambda: {
            "paid_high_volume": "price_tovara_high_volume",
            "paid_turnkey": "price_tovara_turnkey",
        }
    )

    @model_validator(mode="before")
    @classmethod
    def _parse_connector_bindings(cls, value: Any) -> Any:
        return normalize_connector_config(value)

    @model_validator(mode="after")
    def _validate_debounce_bounds(self) -> Self:
        if self.max_debounce_ms < self.dm_debounce_ms:
            raise ValueError("max_debounce_ms must be >= dm_debounce_ms")
        if self.klaviyo_fake_vip_list_id is not None:
            cleaned = self.klaviyo_fake_vip_list_id.strip()
            self.klaviyo_fake_vip_list_id = cleaned or None
        if self.redo_store_id is not None:
            cleaned_store_id = self.redo_store_id.strip()
            self.redo_store_id = cleaned_store_id or None
        return self


def _read_yaml_config(config_path: Path) -> dict[str, Any]:
    try:
        raw_text = config_path.read_text(encoding="utf-8")
    except OSError as error:
        raise RuntimeError(f"Unable to read Tovara config file: {config_path}") from error
    try:
        parsed = yaml.safe_load(raw_text)
    except yaml.YAMLError as error:
        raise RuntimeError(f"Invalid YAML in Tovara config file: {config_path}") from error
    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        raise RuntimeError(f"Tovara config file must contain a mapping: {config_path}")
    parsed_mapping = cast(dict[Any, Any], parsed)
    config: dict[str, Any] = {}
    for key, value in parsed_mapping.items():
        if not isinstance(key, str):
            raise RuntimeError(f"Tovara config keys must be strings: {config_path}")
        config[key] = value
    return config


def _parse_json_string_mapping(
    raw_value: str, env_name: str, mapping_detail: str
) -> dict[str, str]:
    try:
        decoded = json.loads(raw_value)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"{env_name} must be a JSON object") from error
    if not isinstance(decoded, dict):
        raise RuntimeError(f"{env_name} must be a JSON object")
    decoded_mapping = cast(dict[Any, Any], decoded)
    parsed_mapping: dict[str, str] = {}
    for key, value in decoded_mapping.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise RuntimeError(f"{env_name} must map {mapping_detail}")
        parsed_mapping[key] = value
    return parsed_mapping


def _parse_env_value(field_name: str, raw_value: str) -> Any:
    if field_name == "connector_ids":
        return parse_connector_json(raw_value)
    if field_name == "connector_bindings":
        return parse_connector_bindings_json(raw_value)
    if field_name == "stripe_price_ids":
        return _parse_json_string_mapping(raw_value, "STRIPE_PRICE_IDS", "plan names to price IDs")
    if field_name == "bootstrap_token":
        return raw_value or None
    if field_name == "klaviyo_fake_vip_list_id":
        return raw_value.strip() or None
    if field_name in _INT_FIELDS:
        try:
            return int(raw_value)
        except ValueError as error:
            raise RuntimeError(f"{field_name.upper()} must be an integer") from error
    if field_name in _FLOAT_FIELDS:
        try:
            return float(raw_value)
        except ValueError as error:
            raise RuntimeError(f"{field_name.upper()} must be a float") from error
    return raw_value


def _apply_environment_overrides(config: dict[str, Any]) -> dict[str, Any]:
    merged = dict(config)
    for field_name in TovaraSettings.model_fields:
        env_name = field_name.upper()
        if env_name in os.environ:
            merged[field_name] = _parse_env_value(field_name, os.environ[env_name])
    return merged


def _ensure_data_dir(data_dir: Path) -> None:
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        probe_path = data_dir / f".tovara-write-probe-{uuid.uuid4().hex}"
        probe_path.write_text("", encoding="utf-8")
        probe_path.unlink()
    except OSError as error:
        raise RuntimeError(f"DATA_DIR is not creatable or writable: {data_dir}") from error


def load_settings(config_path: Path | None = None) -> TovaraSettings:
    """Load defaults.yaml with runtime overrides and ensure DATA_DIR is writable."""
    resolved_config_path = _DEFAULT_CONFIG_PATH if config_path is None else Path(config_path)
    config = _read_yaml_config(resolved_config_path)
    merged = _apply_environment_overrides(config)
    settings = TovaraSettings(**merged)
    _ensure_data_dir(settings.data_dir)
    return settings
