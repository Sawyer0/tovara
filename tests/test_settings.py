"""Settings loading tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tovara_core.settings import TovaraSettings, load_settings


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


def test_load_settings_applies_environment_overrides_and_custom_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_tovara_environment(monkeypatch)
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    config_path = config_dir / "defaults.yaml"
    config_path.write_text("dm_debounce_ms: 4500\n", encoding="utf-8")
    data_dir = tmp_path / "override-data"
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("DM_DEBOUNCE_MS", "5000")
    monkeypatch.setenv("META_GRAPH_API_VERSION", "v23.0")
    monkeypatch.setenv("BOOTSTRAP_TOKEN", "boot_local")
    monkeypatch.setenv("CONNECTOR_IDS", json.dumps({"shopify": "conn_1", "meta": "conn_2"}))

    settings = load_settings(config_path)

    assert settings.data_dir == data_dir
    assert settings.dm_debounce_ms == 5000
    assert settings.meta_graph_api_version == "v23.0"
    assert settings.bootstrap_token == "boot_local"
    assert settings.connector_ids == {"shopify": "conn_1", "meta": "conn_2"}
    assert settings.max_debounce_ms == 12000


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
