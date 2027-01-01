"""SQLite storage schema, records, and repositories."""

from __future__ import annotations

from tovara_core.storage.connection import immediate_transaction, open_sqlite
from tovara_core.storage.events_outbox_repo import EventsOutboxRepository
from tovara_core.storage.models import (
    AttributionRecord,
    AuditLogRecord,
    IgInquiryRecord,
    InquiryStatus,
    McpEventRecord,
    McpEventSubscriptionRecord,
    OutboxJobKind,
    OutboxJobRecord,
    ReturnReasonRecord,
    ShopifyFulfillmentRecord,
    ShopifyOrderItemRecord,
    ShopifyOrderRecord,
    ShopifyProductRecord,
    ShopifyRefundRecord,
    ShopifyVariantRecord,
    SkuSizeTableRecord,
    StoreConfigRecord,
    XrayRunRecord,
)
from tovara_core.storage.returns_repo import ReturnReasonRepository
from tovara_core.storage.schema import TABLE_NAMES, initialize_schema
from tovara_core.storage.shopify_repo import ShopifyRepository
from tovara_core.storage.sizing_inquiry_repo import (
    InquiryNotFoundError,
    InquiryStateConflictError,
    SizeTableNotFoundError,
    SizingInquiryRepository,
)
from tovara_core.storage.store_config_repo import StoreConfigRepository

__all__ = [
    "TABLE_NAMES",
    "AttributionRecord",
    "AuditLogRecord",
    "EventsOutboxRepository",
    "IgInquiryRecord",
    "InquiryNotFoundError",
    "InquiryStateConflictError",
    "InquiryStatus",
    "McpEventRecord",
    "McpEventSubscriptionRecord",
    "OutboxJobKind",
    "OutboxJobRecord",
    "ReturnReasonRecord",
    "ReturnReasonRepository",
    "ShopifyFulfillmentRecord",
    "ShopifyOrderItemRecord",
    "ShopifyOrderRecord",
    "ShopifyProductRecord",
    "ShopifyRefundRecord",
    "ShopifyRepository",
    "ShopifyVariantRecord",
    "SizeTableNotFoundError",
    "SizingInquiryRepository",
    "SkuSizeTableRecord",
    "StoreConfigRecord",
    "StoreConfigRepository",
    "XrayRunRecord",
    "immediate_transaction",
    "initialize_schema",
    "open_sqlite",
]
