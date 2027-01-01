"""Settings loading tests."""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Literal

import pytest

from tovara_core.settings import TovaraSettings, load_settings, validate_public_https_url


def _clear_tovara_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for field_name in TovaraSettings.model_fields:
        monkeypatch.delenv(field_name.upper(), raising=False)


def test_load_settings_reads_defaults_and_creates_data_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_tovara_environment(monkeypatch)
    data_dir = tmp_path / "sprite-data"
    monkeypatch.setenv("DATA_DIR", str(data_dir))

    settings = load_settings()

    assert isinstance(settings, TovaraSettings)
    assert settings.app_env == "local"
    assert settings.data_dir == data_dir
    assert data_dir.is_dir()
    assert settings.meta_graph_api_version == "v22.0"
    assert settings.shopify_api_version == "2026-10"
    assert settings.dm_debounce_ms == 3000
    assert settings.max_debounce_ms == 12000
    assert settings.monthly_reply_cap_default == 25
    assert settings.min_alert_leak_cents == 50000
    assert settings.attribution_window_hours == 72
    assert settings.meta_comment_hourly_cap == 700
    assert settings.meta_read_rps == 1.8
    assert settings.shopify_cost_floor_ratio == 0.2
    assert settings.connector_ids == {}
    assert settings.bootstrap_token is None
    assert settings.public_base_url == "http://localhost:8080"
    assert settings.stripe_price_ids == {
        "paid_high_volume": "price_tovara_high_volume",
        "paid_turnkey": "price_tovara_turnkey",
    }


def test_load_settings_applies_environment_overrides_and_custom_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_tovara_environment(monkeypatch)
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    config_path = config_dir / "defaults.yaml"
    config_path.write_text("dm_debounce_ms: 4500\n", encoding="utf-8")
    data_dir = tmp_path / "override-data"
    bootstrap_token = f"boot_{secrets.token_hex(8)}"
    stripe_price_ids = {
        "paid_high_volume": f"price_{secrets.token_hex(4)}",
        "paid_turnkey": f"price_{secrets.token_hex(4)}",
    }
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("DM_DEBOUNCE_MS", "5000")
    monkeypatch.setenv("META_GRAPH_API_VERSION", "v23.0")
    monkeypatch.setenv("BOOTSTRAP_TOKEN", bootstrap_token)
    monkeypatch.setenv("CONNECTOR_IDS", json.dumps({"shopify": "conn_1", "meta": "conn_2"}))
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://tovara.example.test")
    monkeypatch.setenv("STRIPE_PRICE_IDS", json.dumps(stripe_price_ids))

    settings = load_settings(config_path)

    assert settings.data_dir == data_dir
    assert settings.dm_debounce_ms == 5000
    assert settings.meta_graph_api_version == "v23.0"
    assert settings.bootstrap_token == bootstrap_token
    assert settings.connector_ids == {"shopify": "conn_1", "meta": "conn_2"}
    assert settings.public_base_url == "https://tovara.example.test"
    assert settings.stripe_price_ids == stripe_price_ids
    assert settings.max_debounce_ms == 12000


def test_load_settings_parses_per_service_structured_connector_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_tovara_environment(monkeypatch)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv(
        "CONNECTOR_IDS",
        json.dumps(
            {
                "stripe": {"provider": "custom_api", "connection_id": "c_stripe"},
                "meta": {"provider": "custom_api", "connection_id": "c_meta"},
                "shopify": "c_shop",
            }
        ),
    )

    settings = load_settings()

    assert settings.connector_ids == {"shopify": "c_shop"}
    assert settings.connector_bindings["stripe"].provider == "custom_api"
    assert settings.connector_bindings["stripe"].connection_id == "c_stripe"
    assert settings.connector_bindings["meta"].connection_id == "c_meta"
    assert settings.connector_bindings["shopify"].provider == "shopify"


@pytest.mark.parametrize(
    "entry",
    [
        {"connection_id": "conn_missing_provider"},
        {"provider": "custom_api", "connection_id": ""},
    ],
)
def test_load_settings_rejects_invalid_structured_connector_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: dict[str, str]
) -> None:
    _clear_tovara_environment(monkeypatch)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CONNECTOR_IDS", json.dumps({"stripe": entry}))

    with pytest.raises(ValueError):
        load_settings()


@pytest.mark.parametrize(
    "raw_value",
    ["not-json", "[]", '"text"', '{"paid_turnkey": 123}', '{"paid_turnkey": null}'],
)
def test_load_settings_fails_loudly_for_invalid_stripe_price_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw_value: str
) -> None:
    _clear_tovara_environment(monkeypatch)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("STRIPE_PRICE_IDS", raw_value)

    with pytest.raises(RuntimeError):
        load_settings()


def test_load_settings_fails_loudly_when_data_dir_is_unwritable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_tovara_environment(monkeypatch)
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("file", encoding="utf-8")
    unwritable_data_dir = blocker / "nested"
    monkeypatch.setenv("DATA_DIR", str(unwritable_data_dir))

    with pytest.raises(RuntimeError) as error:
        load_settings()

    assert str(unwritable_data_dir) in str(error.value)
    assert "DATA_DIR" in str(error.value)


def test_load_settings_fails_loudly_for_missing_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_tovara_environment(monkeypatch)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    missing_config = tmp_path / "missing.yaml"

    with pytest.raises(RuntimeError) as error:
        load_settings(missing_config)

    assert str(missing_config) in str(error.value)


def test_settings_rejects_max_debounce_below_dm_debounce() -> None:
    with pytest.raises(ValueError):
        TovaraSettings(dm_debounce_ms=5000, max_debounce_ms=4000)

    settings = TovaraSettings(dm_debounce_ms=5000, max_debounce_ms=5000)
    assert settings.max_debounce_ms == 5000


def test_empty_flat_connector_ids_load_without_empty_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_tovara_environment(monkeypatch)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CONNECTOR_IDS", '{"shopify":"","meta":"","slack":"","stripe":""}')

    settings = load_settings()

    assert settings.connector_ids == {"shopify": "", "meta": "", "slack": "", "stripe": ""}
    assert settings.connector_bindings == {}


def test_phase_six_settings_defaults_and_overrides() -> None:
    settings = TovaraSettings()
    assert settings.klaviyo_api_revision == "2024-10-15"
    assert settings.klaviyo_fake_vip_list_id is None
    assert settings.gorgias_takeover_timeout_seconds == 5.0
    assert settings.returns_sync_page_limit == 10
    assert settings.redo_store_id is None
    configured = TovaraSettings(
        klaviyo_api_revision="2025-01-01",
        klaviyo_fake_vip_list_id="list_1",
        gorgias_takeover_timeout_seconds=3.0,
        returns_sync_page_limit=4,
        redo_store_id=" store_42 ",
    )
    assert configured.klaviyo_fake_vip_list_id == "list_1"
    assert configured.redo_store_id == "store_42"


def test_connector_bindings_environment_json_is_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_tovara_environment(monkeypatch)
    monkeypatch.setenv(
        "CONNECTOR_BINDINGS",
        '{"stripe":{"provider":" custom_api ","connection_id":" conn_stripe "}}',
    )
    settings = load_settings()

    assert settings.connector_bindings["stripe"].provider == "custom_api"
    assert settings.connector_bindings["stripe"].connection_id == "conn_stripe"


def test_validate_public_https_url_accepts_https_and_local_http_only() -> None:
    assert (
        validate_public_https_url(" https://tovara.example/connect ", app_env="production")
        == "https://tovara.example/connect"
    )
    assert (
        validate_public_https_url(
            "https://checkout.stripe.test/c/pay/cs_1?prefilled=1#top",
            app_env="production",
        )
        == "https://checkout.stripe.test/c/pay/cs_1?prefilled=1#top"
    )
    assert (
        validate_public_https_url(
            "https://tovara.example:8443",
            app_env="staging",
            allow_query_fragment=False,
        )
        == "https://tovara.example:8443"
    )
    for local_url in (
        "http://localhost:8080/connect",
        "http://127.0.0.1:8080/connect",
        "http://testserver/connect",
    ):
        assert validate_public_https_url(local_url, app_env="local") == local_url


@pytest.mark.parametrize(
    ("raw_url", "app_env", "allow_query_fragment"),
    [
        ("http://localhost:8080", "staging", True),
        ("http://localhost:8080", "production", True),
        ("http://127.0.0.1:8080", "production", True),
        ("http://testserver", "production", True),
        ("http://tovara.example", "local", True),
        (r"http://attacker.example\@localhost", "local", True),
        (r"https://tovara.example\evil", "production", True),
        ("https://checkout.stripe.com@attacker.example/pay", "production", True),
        ("https://user:pass@host.example", "production", True),
        ("https://@host.example", "production", True),
        ("https://host.example:99999", "production", True),
        ("https://host.example:abc", "production", True),
        ("https://host.example:0", "production", True),
        ("https://host.example:", "production", True),
        ("https://host.example?x=1", "production", False),
        ("https://host.example#frag", "production", False),
        ("https://host.example?", "production", False),
        ("https://host.example#", "production", False),
        ("javascript:alert(1)", "local", True),
        ("data:text/html,<script>alert(1)</script>", "local", True),
        ("/connect/upgrade", "local", True),
        ("", "local", True),
        ("   ", "local", True),
        ("https://tovara.example/path with space", "local", True),
        ("https://tovara.example/\x00control", "local", True),
        ("https://tovara.example/\nnewline", "local", True),
        ("https:///missing-host", "local", True),
    ],
)
def test_validate_public_https_url_rejects_invalid_urls(
    raw_url: str,
    app_env: Literal["local", "staging", "production"],
    allow_query_fragment: bool,
) -> None:
    with pytest.raises(ValueError):
        validate_public_https_url(
            raw_url,
            app_env=app_env,
            allow_query_fragment=allow_query_fragment,
        )
