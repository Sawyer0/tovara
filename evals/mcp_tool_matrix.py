"""Frozen MCP contract verification and plan-tier/policy-gate outcome matrix."""

from __future__ import annotations

import json
import sqlite3
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from services.mcp_api.mcp_server import create_mcp_server
from tests.clock import ManualClock

from tovara_core.dispatch import PolicyRejectionError, ingest_or_coalesce_inquiry
from tovara_core.dispatch.policy_gate import validate_and_claim_sizing_reply
from tovara_core.events.event_catalog import EVENT_DEFINITIONS
from tovara_core.facade import McpCoreFacade
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    ShopifyProductRecord,
    ShopifyRepository,
    ShopifyVariantRecord,
    SizingInquiryRepository,
    SkuSizeTableRecord,
    StoreConfigRepository,
    initialize_schema,
    open_sqlite,
)

CONTRACT_VERSION = 1
CONTRACT_PATH = Path(__file__).resolve().with_name("tovara-mcp-tools.json")

PlanTier = Literal["free_byo_ai", "paid_high_volume", "paid_turnkey"]
StoreState = Literal["active", "cap_reached", "outbound_paused"]
PLAN_TIERS: tuple[PlanTier, ...] = ("free_byo_ai", "paid_high_volume", "paid_turnkey")
STORE_STATES: tuple[StoreState, ...] = ("active", "cap_reached", "outbound_paused")
MATRIX_MONTHLY_CAP = 5


def canonicalize(value: Any) -> Any:
    """Recursively sort mapping keys and convert values to plain JSON types."""
    if isinstance(value, Mapping):
        mapping = cast(Mapping[object, object], value)
        return {
            str(key): canonicalize(item)
            for key, item in sorted(mapping.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple)):
        return [canonicalize(item) for item in cast(Sequence[object], value)]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def load_contract_artifact(contract_path: Path | None = None) -> dict[str, Any]:
    """Load the frozen MCP tool/event contract lock artifact."""
    path = CONTRACT_PATH if contract_path is None else contract_path
    decoded: Any = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(decoded, dict):
        raise ValueError(f"MCP contract artifact must be a JSON object: {path}")
    return cast(dict[str, Any], decoded)


async def _snapshot_server(facade: McpCoreFacade) -> dict[str, Any]:
    mcp = create_mcp_server(facade)
    tools = await mcp.list_tools()
    tool_entries: dict[str, Any] = {}
    for tool in sorted(tools, key=lambda item: item.name):
        tool_entries[str(tool.name)] = {"input_schema": canonicalize(tool.parameters)}
    extensions_raw = getattr(mcp, "_extensions", {})
    extensions = cast(Mapping[str, Any], extensions_raw)
    extension_entries: dict[str, Any] = {}
    for identifier in sorted(extensions):
        extension: Any = extensions[identifier]
        method_entries: dict[str, Any] = {}
        for binding in cast(Sequence[Any], extension.methods()):
            params_type: Any = binding.params_type
            method_entries[str(binding.method)] = canonicalize(params_type.model_json_schema())
        extension_entries[str(identifier)] = {"methods": method_entries}
    event_entries: dict[str, Any] = {}
    for definition in sorted(EVENT_DEFINITIONS, key=lambda item: str(item["name"])):
        event_entries[str(definition["name"])] = canonicalize(definition)
    return {
        "contract_version": CONTRACT_VERSION,
        "tools": tool_entries,
        "events": event_entries,
        "extensions": extension_entries,
    }


async def collect_live_contract(facade: McpCoreFacade | None = None) -> dict[str, Any]:
    """Collect the live FastMCP tool, extension, and event contract snapshot."""
    if facade is not None:
        return await _snapshot_server(facade)
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        clock = ManualClock()
        settings = TovaraSettings(data_dir=root)
        conn = open_sqlite(root / "contract.sqlite")
        try:
            initialize_schema(conn, clock, settings=settings)
            built = McpCoreFacade(conn, settings, clock)
            try:
                return await _snapshot_server(built)
            finally:
                await built.aclose()
        finally:
            conn.close()


@dataclass(frozen=True)
class SchemaDrift:
    """One structured difference between frozen and live contract artifacts."""

    path: str
    kind: Literal["missing", "unexpected", "changed"]
    expected: Any
    actual: Any

    def render(self) -> str:
        expected_json = json.dumps(canonicalize(self.expected), sort_keys=True)
        actual_json = json.dumps(canonicalize(self.actual), sort_keys=True)
        return f"[{self.kind}] {self.path}: expected={expected_json} actual={actual_json}"


def diff_contracts(expected: Any, actual: Any, prefix: str = "") -> list[SchemaDrift]:
    """Return structured differences between expected and live contract JSON."""
    if isinstance(expected, Mapping) and isinstance(actual, Mapping):
        expected_map = cast(Mapping[str, Any], expected)
        actual_map = cast(Mapping[str, Any], actual)
        drifts: list[SchemaDrift] = []
        for key in sorted(set(expected_map) | set(actual_map)):
            child = f"{prefix}.{key}" if prefix else str(key)
            if key not in actual_map:
                drifts.append(SchemaDrift(child, "missing", expected_map[key], None))
            elif key not in expected_map:
                drifts.append(SchemaDrift(child, "unexpected", None, actual_map[key]))
            else:
                drifts.extend(diff_contracts(expected_map[key], actual_map[key], child))
        return drifts
    if expected != actual:
        return [SchemaDrift(prefix or "<root>", "changed", expected, actual)]
    return []


def format_drift_report(drifts: Sequence[SchemaDrift]) -> str:
    """Render a deterministic structured drift report for test failures."""
    lines = [f"MCP contract schema drift detected ({len(drifts)} differences):"]
    lines.extend(f"- {drift.render()}" for drift in drifts)
    return "\n".join(lines)


async def verify_contract_lock(
    contract_path: Path | None = None,
    *,
    facade: McpCoreFacade | None = None,
) -> list[SchemaDrift]:
    """Compare the frozen artifact against the live FastMCP server contract."""
    expected = load_contract_artifact(contract_path)
    live = await collect_live_contract(facade)
    return diff_contracts(canonicalize(expected), live)


def write_contract_artifact(contract_path: Path, live: dict[str, Any]) -> None:
    """Persist a canonical frozen contract artifact."""
    payload = json.dumps(canonicalize(live), indent=2, sort_keys=True) + "\n"
    contract_path.write_text(payload, encoding="utf-8")


@dataclass(frozen=True)
class MatrixCase:
    """One plan-tier and store-state combination under the policy gate."""

    plan_tier: PlanTier
    state: StoreState
    expected_outcome: str


@dataclass(frozen=True)
class MatrixResult:
    """Observed dispatch outcome for one matrix combination."""

    plan_tier: PlanTier
    state: StoreState
    expected_outcome: str
    actual_outcome: str
    inquiry_status: str
    replies_used: int

    @property
    def matched(self) -> bool:
        return self.actual_outcome == self.expected_outcome


def build_tier_matrix_cases() -> list[MatrixCase]:
    """Build all nine deterministic plan-tier x store-state matrix cases."""
    cases: list[MatrixCase] = []
    for plan_tier in PLAN_TIERS:
        for state in STORE_STATES:
            if state == "outbound_paused":
                expected = "OUTBOUND_PAUSED"
            elif state == "cap_reached" and plan_tier == "free_byo_ai":
                expected = "PLAN_CAP_REACHED"
            else:
                expected = "claimed"
            cases.append(MatrixCase(plan_tier=plan_tier, state=state, expected_outcome=expected))
    return cases


def _seed_approved_catalog(conn: sqlite3.Connection, clock: ManualClock) -> None:
    synced = clock.now_iso()
    shopify = ShopifyRepository(conn)
    shopify.upsert_product(
        ShopifyProductRecord(
            product_id="prod_1",
            title="Boxy Hoodie",
            handle="boxy-hoodie",
            body_html="<p>Heavyweight hoodie</p>",
            product_type="hoodies",
            status="active",
            metafields_json="{}",
            published_at_utc=synced,
            synced_at_utc=synced,
        )
    )
    shopify.upsert_variant(
        ShopifyVariantRecord(
            variant_id="var_l",
            numeric_variant_id="12345",
            product_id="prod_1",
            sku="HOOD-L",
            size_label="L",
            price_cents=4500,
            unit_cost_cents=None,
            available_qty=5,
            synced_at_utc=synced,
        )
    )
    SizingInquiryRepository(conn).create_size_table(
        SkuSizeTableRecord(
            size_table_id="st_1",
            product_id="prod_1",
            version=1,
            status="approved",
            source_kind="shopify_html",
            fit_notes="boxy fit",
            measurements_json=json.dumps(
                {"L": {"chest_cm": 60.96, "length_cm": 72.39}},
                sort_keys=True,
            ),
            ig_media_ids_json="[]",
            approved_by="founder",
            approved_at_utc=synced,
            created_at_utc=synced,
        )
    )


def _run_matrix_case(base_dir: Path, case: MatrixCase) -> MatrixResult:
    case_dir = base_dir / f"{case.plan_tier}__{case.state}"
    case_dir.mkdir(parents=True, exist_ok=True)
    clock = ManualClock()
    settings = TovaraSettings(data_dir=case_dir)
    conn = open_sqlite(case_dir / "tovara.sqlite")
    try:
        initialize_schema(conn, clock, settings=settings)
        store_repo = StoreConfigRepository(conn)
        store_repo.update_fields(
            {
                "shop_domain": "shop.example.com",
                "ig_user_id": "ig_user_1",
                "plan_tier": case.plan_tier,
                "monthly_reply_cap": MATRIX_MONTHLY_CAP,
                "replies_used_this_period": (
                    MATRIX_MONTHLY_CAP if case.state == "cap_reached" else 0
                ),
                "outbound_paused": 1 if case.state == "outbound_paused" else 0,
            },
            clock,
        )
        _seed_approved_catalog(conn, clock)
        inquiry = ingest_or_coalesce_inquiry(
            conn,
            settings,
            clock,
            external_event_id=f"matrix_{case.plan_tier}_{case.state}",
            source_kind="comment",
            text="what size should I get?",
            ig_media_id="media_1",
            product_id="prod_1",
            sender_reply_target_id="c_reply_1",
        )
        try:
            validate_and_claim_sizing_reply(
                conn,
                settings,
                clock,
                inquiry_id=inquiry.inquiry_id,
                idempotency_key=f"key_{case.plan_tier}_{case.state}",
                recommended_size="L",
                variant_id="var_l",
                cited_measurements_cm={"chest_cm": 60.96},
                reply_text="Size L fits you best.",
            )
            actual = "claimed"
        except PolicyRejectionError as error:
            actual = error.code
        stored = SizingInquiryRepository(conn).get_inquiry(inquiry.inquiry_id)
        status = "missing" if stored is None else stored.status
        return MatrixResult(
            plan_tier=case.plan_tier,
            state=case.state,
            expected_outcome=case.expected_outcome,
            actual_outcome=actual,
            inquiry_status=status,
            replies_used=store_repo.get().replies_used_this_period,
        )
    finally:
        conn.close()


def run_tier_matrix(base_dir: Path) -> list[MatrixResult]:
    """Run the nine-case matrix against the real policy gate and SQLite repos."""
    base_dir.mkdir(parents=True, exist_ok=True)
    return [_run_matrix_case(base_dir, case) for case in build_tier_matrix_cases()]


def assert_tier_matrix(base_dir: Path) -> list[MatrixResult]:
    """Assert every matrix combination reaches its deterministic outcome."""
    results = run_tier_matrix(base_dir)
    mismatches = [result for result in results if not result.matched]
    if mismatches:
        report = "\n".join(
            f"{item.plan_tier}/{item.state}: expected={item.expected_outcome} "
            f"actual={item.actual_outcome} status={item.inquiry_status} "
            f"replies_used={item.replies_used}"
            for item in mismatches
        )
        raise AssertionError(f"tier matrix outcome mismatch:\n{report}")
    return results
