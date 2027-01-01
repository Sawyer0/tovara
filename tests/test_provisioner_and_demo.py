"""Tests for host-side Sprite provisioning and the end-to-end Drop Day demo."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import pytest
from scripts import provision_store_sprite
from scripts.demo_drop_day import run_demo

from tovara_core.provisioning import (
    CommandResult,
    ProvisioningCommandError,
    ProvisioningValidationError,
    ProvisionRequest,
    subprocess_runner,
)
from tovara_core.provisioning import provision_store_sprite as run_provisioner

_CONNECTORS = {
    "shopify": "conn_shopify",
    "meta": "conn_meta",
    "slack": "conn_slack",
    "stripe": "conn_stripe",
    "resend": "conn_resend",
    "llm": "conn_llm",
}
_EXPECTED_COMMANDS = [
    ("fly", "sprites", "create", "tovara-acme-store", "--skip-console"),
    (
        "fly",
        "sprites",
        "exec",
        "-s",
        "tovara-acme-store",
        "--",
        "sprite-env",
        "services",
        "create",
        "web",
        "--http-port",
        "8080",
        "--no-stream",
    ),
    (
        "fly",
        "sprites",
        "config",
        "update",
        "tovara-acme-store",
        "--url-auth",
        "public",
    ),
]


class RecordingRunner:
    def __init__(self, *, fail_on_command: int | None = None) -> None:
        self.commands: list[tuple[str, ...]] = []
        self._fail_on_command = fail_on_command

    def __call__(self, argv: Sequence[str]) -> CommandResult:
        command = tuple(str(part) for part in argv)
        self.commands.append(command)
        if self._fail_on_command is not None and len(self.commands) == self._fail_on_command:
            return CommandResult(argv=command, returncode=2, stderr="fly failed")
        return CommandResult(argv=command, returncode=0, stdout="ok")


def _request(**overrides: Any) -> ProvisionRequest:
    params: dict[str, Any] = {
        "store_slug": "acme-store",
        "connector_ids": dict(_CONNECTORS),
        "bootstrap_base_url": "https://sprites.example.test/",
        "bootstrap_token": "boot_test_token_1234",
    }
    params.update(overrides)
    return ProvisionRequest(**params)


def test_provisioner_runs_exact_commands_and_returns_bindings() -> None:
    runner = RecordingRunner()

    result = run_provisioner(_request(), runner=runner)

    assert runner.commands == _EXPECTED_COMMANDS
    assert result.sprite_name == "tovara-acme-store"
    assert result.commands_executed == _EXPECTED_COMMANDS
    assert result.commands == _EXPECTED_COMMANDS
    assert result.connector_bindings == _CONNECTORS
    assert result.connector_ids_json == json.dumps(
        _CONNECTORS, sort_keys=True, separators=(",", ":")
    )
    assert result.bootstrap_url == "https://sprites.example.test/connect"
    assert "bootstrap_token=" not in result.bootstrap_url
    assert "boot_...1234" in result.bootstrap_token_hint
    assert "boot_test_token_1234" not in result.bootstrap_token_hint
    assert "POST /connect/claim" in result.bootstrap_token_hint
    payload = result.to_dict()
    assert payload["sprite_name"] == "tovara-acme-store"
    assert payload["connector_bindings"] == _CONNECTORS
    assert payload["commands_executed"][0][0] == "fly"
    assert payload["dry_run"] is False


def test_provisioner_dry_run_plans_without_invoking_runner() -> None:
    runner = RecordingRunner()

    result = run_provisioner(_request(dry_run=True), runner=runner)

    assert runner.commands == []
    assert result.dry_run is True
    assert result.commands_executed == []
    assert result.commands == _EXPECTED_COMMANDS
    assert result.connector_bindings == _CONNECTORS
    assert result.bootstrap_url == "https://sprites.example.test/connect"
    assert "bootstrap_token=" not in result.bootstrap_url


def test_provisioner_accepts_optional_phase_six_connectors() -> None:
    runner = RecordingRunner()
    optional = {**_CONNECTORS, "gorgias": "conn_gorgias", "redo": "conn_redo"}

    result = run_provisioner(_request(connector_ids=optional, dry_run=True), runner=runner)

    assert result.connector_bindings == optional


def test_provisioner_generates_bootstrap_token_when_omitted() -> None:
    runner = RecordingRunner()

    result = run_provisioner(_request(bootstrap_token=None), runner=runner)

    assert result.bootstrap_url == "https://sprites.example.test/connect"
    assert "bootstrap_token=" not in result.bootstrap_url
    assert result.bootstrap_token_hint.startswith("One-time bootstrap token (boot_...")
    assert "POST /connect/claim" in result.bootstrap_token_hint


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"store_slug": "../evil"}, "store_slug"),
        ({"store_slug": "Bad Slug"}, "store_slug"),
        ({"store_slug": "a"}, "store_slug"),
        ({"sprite_name": "bad name"}, "sprite_name"),
        ({"bootstrap_base_url": "ftp://example.test"}, "bootstrap_base_url"),
        ({"bootstrap_token": "short"}, "bootstrap_token"),
        ({"http_port": 0}, "http_port"),
        (
            {"connector_ids": {key: value for key, value in _CONNECTORS.items() if key != "llm"}},
            "missing connector ids",
        ),
        (
            {
                "connector_ids": {
                    **_CONNECTORS,
                    "meta": "shpat_looks_like_a_secret",
                }
            },
            "third-party secret",
        ),
        (
            {"connector_ids": {**_CONNECTORS, "slack": ""}},
            "connector id",
        ),
        (
            {"connector_ids": {**_CONNECTORS, "unknown": "conn_unknown"}},
            "unsupported connector provider",
        ),
    ],
)
def test_provisioner_validation_rejects_bad_inputs(overrides: dict[str, Any], message: str) -> None:
    runner = RecordingRunner()

    with pytest.raises(ProvisioningValidationError, match=message):
        run_provisioner(_request(**overrides), runner=runner)
    assert runner.commands == []


def test_provisioner_raises_on_nonzero_command_exit() -> None:
    runner = RecordingRunner(fail_on_command=2)

    with pytest.raises(ProvisioningCommandError) as caught:
        run_provisioner(_request(), runner=runner)

    assert caught.value.result.returncode == 2
    assert "fly failed" in str(caught.value)
    assert len(runner.commands) == 2


def test_subprocess_runner_is_importable_callable() -> None:
    assert callable(subprocess_runner)


def test_provision_cli_dry_run_prints_json(
    capsys: pytest.CaptureFixture[str],
) -> None:
    runner = RecordingRunner()
    argv = ["--store-slug", "acme-store", "--bootstrap-token", "boot_cli_token_1234"]
    for provider, connector_id in _CONNECTORS.items():
        argv.extend(["--connector-id", f"{provider}={connector_id}"])
    argv.append("--dry-run")

    exit_code = provision_store_sprite.main(argv, runner=runner)

    assert exit_code == 0
    assert runner.commands == []
    payload = cast(dict[str, Any], json.loads(capsys.readouterr().out))
    assert payload["ok"] is True
    assert payload["dry_run"] is True
    assert payload["sprite_name"] == "tovara-acme-store"
    assert payload["connector_bindings"] == _CONNECTORS
    assert payload["commands_executed"] == []
    assert [tuple(command) for command in payload["planned_commands"]] == _EXPECTED_COMMANDS


def test_provision_cli_returns_one_on_validation_or_command_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing_exit = provision_store_sprite.main(["--store-slug", "acme-store", "--dry-run"])
    assert missing_exit == 1
    error_payload = cast(dict[str, Any], json.loads(capsys.readouterr().err))
    assert error_payload["ok"] is False

    argv = ["--store-slug", "acme-store", "--bootstrap-token", "boot_cli_token_1234"]
    for provider, connector_id in _CONNECTORS.items():
        argv.extend(["--connector-id", f"{provider}={connector_id}"])
    failing_exit = provision_store_sprite.main(argv, runner=RecordingRunner(fail_on_command=1))
    assert failing_exit == 1
    failure_payload = cast(dict[str, Any], json.loads(capsys.readouterr().err))
    assert failure_payload["ok"] is False
    assert "fly failed" in str(failure_payload["error"])


async def test_demo_drop_day_end_to_end(tmp_path: Path) -> None:
    summary = await run_demo(tmp_path)

    assert summary["ok"] is True
    steps = cast(dict[str, Any], summary["steps"])
    assert list(steps) == [
        "shopify_sync",
        "xray_four_checks",
        "size_table_action_approval",
        "byo_ai_sep3415_flow",
        "attribution_refund_clawback",
        "turnkey_cart_reply",
        "prompt_injection_rejected_no_secret_leak",
    ]
    xray_checks = cast(list[str], steps["xray_four_checks"]["check_ids"])
    assert xray_checks == [
        "size_curve_cash_trap",
        "bracketing_and_fake_vips",
        "bad_fit_high_refund_skus",
        "stalled_chargeback_exposure",
    ]
    approval = cast(dict[str, Any], steps["size_table_action_approval"])
    assert approval["status"] == "approved"
    byo = cast(dict[str, Any], steps["byo_ai_sep3415_flow"])
    assert "/cart/" in str(byo["cart_permalink"])
    assert "_agent_ref" in str(byo["mock_reply_text"])
    attribution = cast(dict[str, Any], steps["attribution_refund_clawback"])
    assert attribution["gross_cents"] == 12000
    assert attribution["clawback_cents"] == 4500
    assert attribution["net_cents"] == 7500
    turnkey = cast(dict[str, Any], steps["turnkey_cart_reply"])
    assert turnkey["slack_with_action_links"] >= 1
    assert turnkey["resend_with_action_links"] >= 1
    injection = cast(dict[str, Any], steps["prompt_injection_rejected_no_secret_leak"])
    assert injection["inquiry_status"] == "escalated"
    assert summary["meta_replies"] == 2
    assert summary["gateway_requests"] >= 10
    assert (tmp_path / "data" / "tovara.sqlite").is_file()


def test_demo_module_cli_returns_zero() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, "-m", "scripts.demo_drop_day"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "[PASS] Shopify sync" in completed.stdout
    assert "[PASS] Prompt injection escalated" in completed.stdout
    assert "[PASS] Drop Day demo completed" in completed.stdout
