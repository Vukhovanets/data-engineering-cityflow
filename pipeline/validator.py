from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

CONTRACT_PATH = Path("contracts/cityflow_v1.json")

REQUIRED_EXPORT_FILES = (
    "core_customers.json",
    "core_merchants.json",
    "core_products.json",
    "core_orders.json",
    "core_order_items.json",
    "api_orders.json",
    "events.json",
)

ORDER_BUSINESS_FIELDS = (
    "order_id",
    "customer_id",
    "merchant_id",
    "created_at",
    "order_status",
    "currency",
    "subtotal_amount",
    "delivery_fee",
    "discount_amount",
    "total_amount",
)

ITEM_BUSINESS_FIELDS = (
    "order_item_id",
    "order_id",
    "product_id",
    "quantity",
    "unit_price",
    "line_discount",
    "line_total",
    "currency",
)

EVENT_BUSINESS_FIELDS = (
    "event_id",
    "delivery_id",
    "order_id",
    "event_type",
    "occurred_at",
    "available_at",
    "courier_id",
    "service_zone_id",
    "payload_version",
)


@dataclass
class RowDecision:
    source_name: str
    source_row_no: int
    entity: str
    business_key: str | None
    payload: Any
    decision: str = "accepted"
    reason_codes: list[str] = field(default_factory=list)
    normalized: dict[str, Any] | None = None

    def reject(self, code: str) -> None:
        self.decision = "rejected"
        if code not in self.reason_codes:
            self.reason_codes.append(code)


def load_contract(path: Path = CONTRACT_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt.astimezone(timezone.utc)


def parse_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None or isinstance(value, float):
        return None
    if isinstance(value, int):
        return Decimal(value).quantize(Decimal("0.01"))
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            d = Decimal(s)
        except InvalidOperation:
            return None
        if not d.is_finite():
            return None
        return d.quantize(Decimal("0.01"))
    return None


def parse_positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
        return num if num > 0 else None
    return None


def is_valid_id(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def normalize_order(row: Any, contract: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    reasons: list[str] = []
    if not isinstance(row, dict):
        return None, ["INVALID_IDENTIFIER"]

    order_id = row.get("order_id")
    customer_id = row.get("customer_id")
    merchant_id = row.get("merchant_id")
    if not (is_valid_id(order_id) and is_valid_id(customer_id) and is_valid_id(merchant_id)):
        reasons.append("INVALID_IDENTIFIER")

    created_at = parse_timestamp(row.get("created_at"))
    subtotal = parse_decimal(row.get("subtotal_amount"))
    delivery_fee = parse_decimal(row.get("delivery_fee"))
    discount = parse_decimal(row.get("discount_amount"))
    total = parse_decimal(row.get("total_amount"))

    if created_at is None or None in (subtotal, delivery_fee, discount, total):
        reasons.append("INVALID_TYPE_OR_FORMAT")

    currency = row.get("currency")
    status = row.get("order_status")
    if (
        not isinstance(currency, str)
        or currency not in contract["allowed_currencies"]
        or not isinstance(status, str)
        or status not in contract["allowed_order_statuses"]
        or (subtotal is not None and subtotal < Decimal("0.00"))
        or (delivery_fee is not None and delivery_fee < Decimal("0.00"))
        or (discount is not None and discount < Decimal("0.00"))
        or (total is not None and total < Decimal("0.00"))
    ):
        reasons.append("DOMAIN_CONSTRAINT_FAILED")

    if reasons:
        return None, reasons

    return {
        "order_id": order_id.strip(),
        "customer_id": customer_id.strip(),
        "merchant_id": merchant_id.strip(),
        "created_at": created_at,
        "order_status": status,
        "currency": currency,
        "subtotal_amount": subtotal,
        "delivery_fee": delivery_fee,
        "discount_amount": discount,
        "total_amount": total,
    }, []


def normalize_item(row: Any, contract: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    reasons: list[str] = []
    if not isinstance(row, dict):
        return None, ["INVALID_IDENTIFIER"]

    item_id = row.get("order_item_id")
    order_id = row.get("order_id")
    product_id = row.get("product_id")
    if not (is_valid_id(item_id) and is_valid_id(order_id) and is_valid_id(product_id)):
        reasons.append("INVALID_IDENTIFIER")

    qty = parse_positive_int(row.get("quantity"))
    unit_price = parse_decimal(row.get("unit_price"))
    line_discount = parse_decimal(row.get("line_discount"))
    line_total = parse_decimal(row.get("line_total"))

    if qty is None or None in (unit_price, line_discount, line_total):
        reasons.append("INVALID_TYPE_OR_FORMAT")

    currency = row.get("currency")
    if (
        not isinstance(currency, str)
        or currency not in contract["allowed_currencies"]
        or (unit_price is not None and unit_price < Decimal("0.00"))
        or (line_discount is not None and line_discount < Decimal("0.00"))
        or (line_total is not None and line_total < Decimal("0.00"))
    ):
        reasons.append("DOMAIN_CONSTRAINT_FAILED")

    if reasons:
        return None, reasons

    return {
        "order_item_id": item_id.strip(),
        "order_id": order_id.strip(),
        "product_id": product_id.strip(),
        "quantity": qty,
        "unit_price": unit_price,
        "line_discount": line_discount,
        "line_total": line_total,
        "currency": currency,
    }, []


def normalize_event(row: Any, contract: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    reasons: list[str] = []
    if not isinstance(row, dict):
        return None, ["INVALID_IDENTIFIER"]

    event_id = row.get("event_id")
    order_id = row.get("order_id")
    if not (is_valid_id(event_id) and is_valid_id(order_id)):
        reasons.append("INVALID_IDENTIFIER")

    delivery_id = row.get("delivery_id")
    event_type = row.get("event_type")
    payload_version = row.get("payload_version")
    raw_occurred = row.get("occurred_at")
    raw_available = row.get("available_at")

    if (
        not is_valid_id(delivery_id)
        or not isinstance(event_type, str)
        or event_type not in contract["allowed_event_types"]
        or isinstance(payload_version, bool)
        or payload_version != 1
        or raw_occurred is None
        or raw_available is None
    ):
        reasons.append("INVALID_EVENT")

    occurred_at = parse_timestamp(raw_occurred)
    available_at = parse_timestamp(raw_available)
    if (raw_occurred is not None and occurred_at is None) or (raw_available is not None and available_at is None):
        reasons.append("INVALID_TYPE_OR_FORMAT")

    if reasons:
        return None, reasons

    courier_id = row.get("courier_id")
    service_zone_id = row.get("service_zone_id")
    return {
        "event_id": event_id.strip(),
        "delivery_id": delivery_id.strip(),
        "order_id": order_id.strip(),
        "event_type": event_type,
        "occurred_at": occurred_at,
        "available_at": available_at,
        "courier_id": courier_id.strip() if isinstance(courier_id, str) and courier_id.strip() else None,
        "service_zone_id": service_zone_id.strip() if isinstance(service_zone_id, str) and service_zone_id.strip() else None,
        "payload_version": 1,
    }, []


def business_signature(norm: dict[str, Any], fields: tuple[str, ...]) -> tuple[Any, ...]:
    sig: list[Any] = []
    for f in fields:
        val = norm.get(f)
        if isinstance(val, datetime):
            sig.append(val.isoformat())
        elif isinstance(val, Decimal):
            sig.append(str(val))
        else:
            sig.append(val)
    return tuple(sig)


def deduplicate_and_detect_conflicts(
    decisions: list[RowDecision],
    fields: tuple[str, ...],
) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[RowDecision]] = {}
    for d in decisions:
        if d.decision == "rejected" or not d.business_key or d.normalized is None:
            continue
        groups.setdefault(d.business_key, []).append(d)

    accepted_by_key: dict[str, dict[str, Any]] = {}
    for key, grp in groups.items():
        grp.sort(key=lambda x: (x.source_name, x.source_row_no))
        signatures = {business_signature(item.normalized, fields) for item in grp if item.normalized is not None}
        if len(signatures) > 1:
            for item in grp:
                item.reject("CONFLICTING_RECORD")
        else:
            first = grp[0]
            first.decision = "accepted"
            accepted_by_key[key] = first.normalized
            for dup in grp[1:]:
                dup.decision = "duplicate"
                if "DUPLICATE_RECORD" not in dup.reason_codes:
                    dup.reason_codes.append("DUPLICATE_RECORD")
    return accepted_by_key


def verify_manifest(input_dir: Path) -> tuple[bool, dict[str, Any], str | None]:
    manifest_path = input_dir / "manifest.json"
    if not manifest_path.exists():
        return False, {}, "MANIFEST_MISSING"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return False, {}, "MANIFEST_INVALID"

    files_meta = manifest.get("files")
    if not isinstance(files_meta, dict):
        return False, manifest, "MANIFEST_INVALID"

    for fname in REQUIRED_EXPORT_FILES:
        if fname not in files_meta:
            return False, manifest, "INCOMPLETE_EXPORT"
        fpath = input_dir / fname
        if not fpath.exists():
            return False, manifest, "INCOMPLETE_EXPORT"
        raw = fpath.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()
        meta = files_meta[fname]
        if actual_sha != meta.get("sha256"):
            return False, manifest, "CHECKSUM_MISMATCH"
        try:
            rows = json.loads(raw.decode("utf-8"))
        except Exception:
            return False, manifest, "INVALID_JSON"
        if not isinstance(rows, list) or len(rows) != meta.get("rows"):
            return False, manifest, "ROW_COUNT_MISMATCH"

    return True, manifest, None


def validate_records(
    *,
    orders_sources: list[tuple[str, list[Any]]],
    items_sources: list[tuple[str, list[Any]]],
    events_sources: list[tuple[str, list[Any]]],
    valid_customers: set[str] | None,
    valid_merchants: set[str] | None,
    valid_products: set[str] | None,
    reference_time: datetime,
    contract: dict[str, Any],
) -> dict[str, Any]:
    order_decisions: list[RowDecision] = []
    for src_name, rows in orders_sources:
        for idx, row in enumerate(rows, start=1):
            bkey = row.get("order_id").strip() if isinstance(row, dict) and isinstance(row.get("order_id"), str) and row.get("order_id").strip() else None
            dec = RowDecision(source_name=src_name, source_row_no=idx, entity="orders", business_key=bkey, payload=row)
            norm, reasons = normalize_order(row, contract)
            if reasons:
                for r in reasons:
                    dec.reject(r)
            else:
                dec.normalized = norm
            order_decisions.append(dec)

    accepted_orders = deduplicate_and_detect_conflicts(order_decisions, ORDER_BUSINESS_FIELDS)

    if valid_customers is not None and valid_merchants is not None:
        rejected_order_keys: set[str] = set()
        for dec in order_decisions:
            if dec.decision in ("accepted", "duplicate") and dec.normalized is not None:
                if dec.normalized["customer_id"] not in valid_customers or dec.normalized["merchant_id"] not in valid_merchants:
                    dec.reject("PARENT_REJECTED")
                    if dec.business_key:
                        rejected_order_keys.add(dec.business_key)
        for key in rejected_order_keys:
            accepted_orders.pop(key, None)

    item_decisions: list[RowDecision] = []
    for src_name, rows in items_sources:
        for idx, row in enumerate(rows, start=1):
            bkey = row.get("order_item_id").strip() if isinstance(row, dict) and isinstance(row.get("order_item_id"), str) and row.get("order_item_id").strip() else None
            dec = RowDecision(source_name=src_name, source_row_no=idx, entity="order_items", business_key=bkey, payload=row)
            norm, reasons = normalize_item(row, contract)
            if reasons:
                for r in reasons:
                    dec.reject(r)
            else:
                dec.normalized = norm
            item_decisions.append(dec)

    accepted_items = deduplicate_and_detect_conflicts(item_decisions, ITEM_BUSINESS_FIELDS)
    rejected_item_keys: set[str] = set()
    for dec in item_decisions:
        if dec.decision in ("accepted", "duplicate") and dec.normalized is not None:
            parent_order_ok = dec.normalized["order_id"] in accepted_orders
            parent_product_ok = True if valid_products is None else (dec.normalized["product_id"] in valid_products)
            if not parent_order_ok or not parent_product_ok:
                dec.reject("PARENT_REJECTED")
                if dec.business_key:
                    rejected_item_keys.add(dec.business_key)
    for key in rejected_item_keys:
        accepted_items.pop(key, None)

    event_decisions: list[RowDecision] = []
    for src_name, rows in events_sources:
        for idx, row in enumerate(rows, start=1):
            bkey = row.get("event_id").strip() if isinstance(row, dict) and isinstance(row.get("event_id"), str) and row.get("event_id").strip() else None
            dec = RowDecision(source_name=src_name, source_row_no=idx, entity="events", business_key=bkey, payload=row)
            norm, reasons = normalize_event(row, contract)
            if reasons:
                for r in reasons:
                    dec.reject(r)
            else:
                dec.normalized = norm
            event_decisions.append(dec)

    accepted_events = deduplicate_and_detect_conflicts(event_decisions, EVENT_BUSINESS_FIELDS)
    rejected_event_keys: set[str] = set()
    for dec in event_decisions:
        if dec.decision in ("accepted", "duplicate") and dec.normalized is not None:
            if dec.normalized["order_id"] not in accepted_orders:
                dec.reject("PARENT_REJECTED")
                if dec.business_key:
                    rejected_event_keys.add(dec.business_key)
    for key in rejected_event_keys:
        accepted_events.pop(key, None)

    q09_count = 0
    for ord_data in accepted_orders.values():
        expected_total = ord_data["subtotal_amount"] + ord_data["delivery_fee"] - ord_data["discount_amount"]
        if abs(ord_data["total_amount"] - expected_total) > Decimal("0.01"):
            q09_count += 1

    q10_count = 0
    max_available: datetime | None = None
    for ev_data in accepted_events.values():
        av = ev_data["available_at"]
        if max_available is None or av > max_available:
            max_available = av
    if max_available is not None and (reference_time - max_available) > timedelta(days=contract["freshness_max_age_days"]):
        q10_count = 1

    all_decisions = order_decisions + item_decisions + event_decisions

    blocked_reason: str | None = None
    if order_decisions and not accepted_orders:
        blocked_reason = "NO_ACCEPTED_ORDERS"
    elif item_decisions and not accepted_items:
        blocked_reason = "NO_ACCEPTED_ITEMS"
    elif event_decisions and not accepted_events:
        blocked_reason = "NO_ACCEPTED_EVENTS"

    status = "BLOCKED" if blocked_reason else ("WARN" if (q09_count > 0 or q10_count > 0) else "PASS")

    rule_counts: dict[str, tuple[str, int]] = {
        "Q01": ("BLOCK", 1 if blocked_reason else 0),
        "Q02": ("REJECT", sum(1 for d in all_decisions if "INVALID_IDENTIFIER" in d.reason_codes)),
        "Q03": ("REJECT", sum(1 for d in all_decisions if "INVALID_TYPE_OR_FORMAT" in d.reason_codes)),
        "Q04": ("REJECT", sum(1 for d in all_decisions if "DOMAIN_CONSTRAINT_FAILED" in d.reason_codes)),
        "Q05": ("DUPLICATE", sum(1 for d in all_decisions if "DUPLICATE_RECORD" in d.reason_codes)),
        "Q06": ("REJECT", sum(1 for d in all_decisions if "CONFLICTING_RECORD" in d.reason_codes)),
        "Q07": ("REJECT", sum(1 for d in all_decisions if "PARENT_REJECTED" in d.reason_codes)),
        "Q08": ("REJECT", sum(1 for d in all_decisions if "INVALID_EVENT" in d.reason_codes)),
        "Q09": ("WARN", q09_count),
        "Q10": ("WARN", q10_count),
    }

    return {
        "status": status,
        "error_code": blocked_reason,
        "decisions": all_decisions,
        "order_decisions": order_decisions,
        "item_decisions": item_decisions,
        "event_decisions": event_decisions,
        "accepted_orders": accepted_orders,
        "accepted_items": accepted_items,
        "accepted_events": accepted_events,
        "rule_counts": rule_counts,
        "max_available_at": max_available.isoformat() if max_available else None,
    }


def validate_fixture_data(
    fixture: dict[str, Any],
    reference_time_str: str | None = None,
    contract_path: Path = CONTRACT_PATH,
) -> dict[str, Any]:
    contract = load_contract(contract_path)
    ref_str = reference_time_str or fixture.get("reference_time") or "2026-09-08T08:00:00Z"
    ref_time = parse_timestamp(ref_str)
    if ref_time is None:
        raise ValueError("Invalid reference_time")

    orders = fixture.get("orders", [])
    events = fixture.get("events", [])
    expected_events = fixture.get("expected_event_rows")

    if expected_events is not None and len(events) != expected_events:
        return {
            "status": "BLOCKED",
            "error_code": "INCOMPLETE_EVENT_BATCH",
            "publish": False,
            "event_counts": {"input": len(events), "accepted": 0, "rejected": 0, "duplicate": 0},
            "accepted_event_ids": set(),
        }

    res = validate_records(
        orders_sources=[("fixture_orders", orders)],
        items_sources=[],
        events_sources=[("fixture_events", events)],
        valid_customers=None,
        valid_merchants=None,
        valid_products=None,
        reference_time=ref_time,
        contract=contract,
    )

    ev_decs = res["event_decisions"]
    return {
        "status": res["status"],
        "error_code": res["error_code"],
        "publish": res["status"] in ("PASS", "WARN"),
        "event_counts": {
            "input": len(ev_decs),
            "accepted": sum(1 for d in ev_decs if d.decision == "accepted"),
            "rejected": sum(1 for d in ev_decs if d.decision == "rejected"),
            "duplicate": sum(1 for d in ev_decs if d.decision == "duplicate"),
        },
        "accepted_event_ids": set(res["accepted_events"].keys()),
        "decisions": ev_decs,
        "rule_counts": res["rule_counts"],
    }


def verify_manifest(input_dir: Path) -> tuple[bool, dict[str, Any], str | None]:
    manifest_path = input_dir / "manifest.json"
    if not manifest_path.exists():
        return False, {}, "MANIFEST_MISSING"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return False, {}, "MANIFEST_INVALID"

    files_meta = manifest.get("files")
    if not isinstance(files_meta, dict):
        return False, manifest, "MANIFEST_INVALID"

    for fname in REQUIRED_EXPORT_FILES:
        if fname not in files_meta:
            return False, manifest, "INCOMPLETE_EXPORT"
        fpath = input_dir / fname
        if not fpath.exists():
            return False, manifest, "INCOMPLETE_EXPORT"
        raw = fpath.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()
        meta = files_meta[fname]
        if actual_sha != meta.get("sha256"):
            return False, manifest, "CHECKSUM_MISMATCH"
        try:
            rows = json.loads(raw.decode("utf-8"))
        except Exception:
            return False, manifest, "INVALID_JSON"
        if not isinstance(rows, list) or len(rows) != meta.get("rows"):
            return False, manifest, "ROW_COUNT_MISMATCH"

    return True, manifest, None


def validate_records(
    *,
    orders_sources: list[tuple[str, list[Any]]],
    items_sources: list[tuple[str, list[Any]]],
    events_sources: list[tuple[str, list[Any]]],
    valid_customers: set[str] | None,
    valid_merchants: set[str] | None,
    valid_products: set[str] | None,
    reference_time: datetime,
    contract: dict[str, Any],
) -> dict[str, Any]:
    order_decisions: list[RowDecision] = []
    for src_name, rows in orders_sources:
        for idx, row in enumerate(rows, start=1):
            bkey = row.get("order_id").strip() if isinstance(row, dict) and isinstance(row.get("order_id"), str) and row.get("order_id").strip() else None
            dec = RowDecision(source_name=src_name, source_row_no=idx, entity="orders", business_key=bkey, payload=row)
            norm, reasons = normalize_order(row, contract)
            if reasons:
                for r in reasons:
                    dec.reject(r)
            else:
                dec.normalized = norm
            order_decisions.append(dec)

    accepted_orders = deduplicate_and_detect_conflicts(order_decisions, ORDER_BUSINESS_FIELDS)

    if valid_customers is not None and valid_merchants is not None:
        rejected_order_keys: set[str] = set()
        for dec in order_decisions:
            if dec.decision in ("accepted", "duplicate") and dec.normalized is not None:
                if dec.normalized["customer_id"] not in valid_customers or dec.normalized["merchant_id"] not in valid_merchants:
                    dec.reject("PARENT_REJECTED")
                    if dec.business_key:
                        rejected_order_keys.add(dec.business_key)
        for key in rejected_order_keys:
            accepted_orders.pop(key, None)

    item_decisions: list[RowDecision] = []
    for src_name, rows in items_sources:
        for idx, row in enumerate(rows, start=1):
            bkey = row.get("order_item_id").strip() if isinstance(row, dict) and isinstance(row.get("order_item_id"), str) and row.get("order_item_id").strip() else None
            dec = RowDecision(source_name=src_name, source_row_no=idx, entity="order_items", business_key=bkey, payload=row)
            norm, reasons = normalize_item(row, contract)
            if reasons:
                for r in reasons:
                    dec.reject(r)
            else:
                dec.normalized = norm
            item_decisions.append(dec)

    accepted_items = deduplicate_and_detect_conflicts(item_decisions, ITEM_BUSINESS_FIELDS)
    rejected_item_keys: set[str] = set()
    for dec in item_decisions:
        if dec.decision in ("accepted", "duplicate") and dec.normalized is not None:
            parent_order_ok = dec.normalized["order_id"] in accepted_orders
            parent_product_ok = True if valid_products is None else (dec.normalized["product_id"] in valid_products)
            if not parent_order_ok or not parent_product_ok:
                dec.reject("PARENT_REJECTED")
                if dec.business_key:
                    rejected_item_keys.add(dec.business_key)
    for key in rejected_item_keys:
        accepted_items.pop(key, None)

    event_decisions: list[RowDecision] = []
    for src_name, rows in events_sources:
        for idx, row in enumerate(rows, start=1):
            bkey = row.get("event_id").strip() if isinstance(row, dict) and isinstance(row.get("event_id"), str) and row.get("event_id").strip() else None
            dec = RowDecision(source_name=src_name, source_row_no=idx, entity="events", business_key=bkey, payload=row)
            norm, reasons = normalize_event(row, contract)
            if reasons:
                for r in reasons:
                    dec.reject(r)
            else:
                dec.normalized = norm
            event_decisions.append(dec)

    accepted_events = deduplicate_and_detect_conflicts(event_decisions, EVENT_BUSINESS_FIELDS)
    rejected_event_keys: set[str] = set()
    for dec in event_decisions:
        if dec.decision in ("accepted", "duplicate") and dec.normalized is not None:
            if dec.normalized["order_id"] not in accepted_orders:
                dec.reject("PARENT_REJECTED")
                if dec.business_key:
                    rejected_event_keys.add(dec.business_key)
    for key in rejected_event_keys:
        accepted_events.pop(key, None)

    q09_count = 0
    for ord_data in accepted_orders.values():
        expected_total = ord_data["subtotal_amount"] + ord_data["delivery_fee"] - ord_data["discount_amount"]
        if abs(ord_data["total_amount"] - expected_total) > Decimal("0.01"):
            q09_count += 1

    q10_count = 0
    max_available: datetime | None = None
    for ev_data in accepted_events.values():
        av = ev_data["available_at"]
        if max_available is None or av > max_available:
            max_available = av
    if max_available is not None and (reference_time - max_available) > timedelta(days=contract["freshness_max_age_days"]):
        q10_count = 1

    all_decisions = order_decisions + item_decisions + event_decisions

    blocked_reason: str | None = None
    if order_decisions and not accepted_orders:
        blocked_reason = "NO_ACCEPTED_ORDERS"
    elif item_decisions and not accepted_items:
        blocked_reason = "NO_ACCEPTED_ITEMS"
    elif event_decisions and not accepted_events:
        blocked_reason = "NO_ACCEPTED_EVENTS"

    status = "BLOCKED" if blocked_reason else ("WARN" if (q09_count > 0 or q10_count > 0) else "PASS")

    rule_counts: dict[str, tuple[str, int]] = {
        "Q01": ("BLOCK", 1 if blocked_reason else 0),
        "Q02": ("REJECT", sum(1 for d in all_decisions if "INVALID_IDENTIFIER" in d.reason_codes)),
        "Q03": ("REJECT", sum(1 for d in all_decisions if "INVALID_TYPE_OR_FORMAT" in d.reason_codes)),
        "Q04": ("REJECT", sum(1 for d in all_decisions if "DOMAIN_CONSTRAINT_FAILED" in d.reason_codes)),
        "Q05": ("DUPLICATE", sum(1 for d in all_decisions if "DUPLICATE_RECORD" in d.reason_codes)),
        "Q06": ("REJECT", sum(1 for d in all_decisions if "CONFLICTING_RECORD" in d.reason_codes)),
        "Q07": ("REJECT", sum(1 for d in all_decisions if "PARENT_REJECTED" in d.reason_codes)),
        "Q08": ("REJECT", sum(1 for d in all_decisions if "INVALID_EVENT" in d.reason_codes)),
        "Q09": ("WARN", q09_count),
        "Q10": ("WARN", q10_count),
    }

    return {
        "status": status,
        "error_code": blocked_reason,
        "decisions": all_decisions,
        "order_decisions": order_decisions,
        "item_decisions": item_decisions,
        "event_decisions": event_decisions,
        "accepted_orders": accepted_orders,
        "accepted_items": accepted_items,
        "accepted_events": accepted_events,
        "rule_counts": rule_counts,
        "max_available_at": max_available.isoformat() if max_available else None,
    }


def validate_fixture_data(
    fixture: dict[str, Any],
    reference_time_str: str | None = None,
    contract_path: Path = CONTRACT_PATH,
) -> dict[str, Any]:
    contract = load_contract(contract_path)
    ref_str = reference_time_str or fixture.get("reference_time") or "2026-09-08T08:00:00Z"
    ref_time = parse_timestamp(ref_str)
    if ref_time is None:
        raise ValueError("Invalid reference_time")

    orders = fixture.get("orders", [])
    events = fixture.get("events", [])
    expected_events = fixture.get("expected_event_rows")

    if expected_events is not None and len(events) != expected_events:
        return {
            "status": "BLOCKED",
            "error_code": "INCOMPLETE_EVENT_BATCH",
            "publish": False,
            "event_counts": {"input": len(events), "accepted": 0, "rejected": 0, "duplicate": 0},
            "accepted_event_ids": set(),
        }

    res = validate_records(
        orders_sources=[("fixture_orders", orders)],
        items_sources=[],
        events_sources=[("fixture_events", events)],
        valid_customers=None,
        valid_merchants=None,
        valid_products=None,
        reference_time=ref_time,
        contract=contract,
    )

    ev_decs = res["event_decisions"]
    return {
        "status": res["status"],
        "error_code": res["error_code"],
        "publish": res["status"] in ("PASS", "WARN"),
        "event_counts": {
            "input": len(ev_decs),
            "accepted": sum(1 for d in ev_decs if d.decision == "accepted"),
            "rejected": sum(1 for d in ev_decs if d.decision == "rejected"),
            "duplicate": sum(1 for d in ev_decs if d.decision == "duplicate"),
        },
        "accepted_event_ids": set(res["accepted_events"].keys()),
        "decisions": ev_decs,
        "rule_counts": res["rule_counts"],
    }


def run_quality_pipeline(
    *,
    student_id: str,
    input_dir: Path,
    reference_time_str: str,
    scope: str = "project",
    fail_before_commit: bool = False,
    contract_path: Path = CONTRACT_PATH,
) -> tuple[int, dict[str, Any]]:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL is not set")

    ref_time = parse_timestamp(reference_time_str)
    if ref_time is None:
        raise RuntimeError("Invalid reference_time")

    contract = load_contract(contract_path)
    run_id = uuid.uuid4()
    manifest_ok, manifest, manifest_err = verify_manifest(input_dir)

    import psycopg

    with psycopg.connect(dsn) as conn:
        conn.execute(
            """
            INSERT INTO quality.runs (
                run_id, student_id, scope, reference_time, contract_version, status, source_manifest
            ) VALUES (%s, %s, %s, %s, %s, 'RUNNING', %s::jsonb)
            """,
            (run_id, student_id, scope, ref_time, contract["contract_version"], json.dumps(manifest, ensure_ascii=False)),
        )
        conn.commit()

    if not manifest_ok:
        with psycopg.connect(dsn) as conn:
            conn.execute(
                """
                INSERT INTO quality.rule_results (run_id, rule_id, severity, failed_count, details)
                VALUES (%s, 'Q01', 'BLOCK', 1, %s::jsonb)
                """,
                (run_id, json.dumps({"reason": manifest_err})),
            )
            conn.execute(
                """
                UPDATE quality.runs
                SET status = 'BLOCKED', finished_at = clock_timestamp(), error_code = %s
                WHERE run_id = %s
                """,
                (manifest_err, run_id),
            )
            conn.commit()
        return 2, {"run_id": str(run_id), "status": "BLOCKED", "error_code": manifest_err, "report_path": "docs/lab05/results.md"}

    customers = json.loads((input_dir / "core_customers.json").read_text(encoding="utf-8"))
    merchants = json.loads((input_dir / "core_merchants.json").read_text(encoding="utf-8"))
    products = json.loads((input_dir / "core_products.json").read_text(encoding="utf-8"))
    core_orders = json.loads((input_dir / "core_orders.json").read_text(encoding="utf-8"))
    core_items = json.loads((input_dir / "core_order_items.json").read_text(encoding="utf-8"))
    api_orders = json.loads((input_dir / "api_orders.json").read_text(encoding="utf-8"))
    events = json.loads((input_dir / "events.json").read_text(encoding="utf-8"))

    valid_customers = {r["customer_id"] for r in customers if isinstance(r, dict) and is_valid_id(r.get("customer_id"))}
    valid_merchants = {r["merchant_id"] for r in merchants if isinstance(r, dict) and is_valid_id(r.get("merchant_id"))}
    valid_products = {r["product_id"] for r in products if isinstance(r, dict) and is_valid_id(r.get("product_id"))}

    res = validate_records(
        orders_sources=[("core_orders", core_orders), ("api_orders", api_orders)],
        items_sources=[("core_order_items", core_items)],
        events_sources=[("events", events)],
        valid_customers=valid_customers,
        valid_merchants=valid_merchants,
        valid_products=valid_products,
        reference_time=ref_time,
        contract=contract,
    )

    try:
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                for dec in res["decisions"]:
                    cur.execute(
                        """
                        INSERT INTO quality.row_decisions (
                            run_id, source_name, source_row_no, business_key, decision, reason_codes
                        ) VALUES (%s, %s, %s, %s, %s, %s::jsonb)
                        """,
                        (run_id, dec.source_name, dec.source_row_no, dec.business_key, dec.decision, json.dumps(dec.reason_codes, ensure_ascii=False)),
                    )
                    if dec.decision == "rejected":
                        cur.execute(
                            """
                            INSERT INTO quarantine.records (
                                run_id, source_name, source_row_no, payload, reason_codes
                            ) VALUES (%s, %s, %s, %s::jsonb, %s::jsonb)
                            """,
                            (run_id, dec.source_name, dec.source_row_no, json.dumps(dec.payload, ensure_ascii=False, default=str), json.dumps(dec.reason_codes, ensure_ascii=False)),
                        )

                for rule_id, (severity, failed_count) in res["rule_counts"].items():
                    details = {"reference_time": ref_time.isoformat(), "max_available_at": res["max_available_at"]} if rule_id == "Q10" else {}
                    cur.execute(
                        """
                        INSERT INTO quality.rule_results (
                            run_id, rule_id, severity, failed_count, details
                        ) VALUES (%s, %s, %s, %s, %s::jsonb)
                        """,
                        (run_id, rule_id, severity, failed_count, json.dumps(details)),
                    )

                if res["status"] == "BLOCKED":
                    cur.execute(
                        """
                        UPDATE quality.runs
                        SET status = 'BLOCKED', finished_at = clock_timestamp(), error_code = %s
                        WHERE run_id = %s
                        """,
                        (res["error_code"], run_id),
                    )
                    conn.commit()
                    return 2, {"run_id": str(run_id), "status": "BLOCKED", "error_code": res["error_code"], "report_path": "docs/lab05/results.md"}

                if scope == "project":
                    cur.execute("DELETE FROM validated.delivery_events")
                    cur.execute("DELETE FROM validated.order_items")
                    cur.execute("DELETE FROM validated.orders")

                    for ord_data in res["accepted_orders"].values():
                        cur.execute(
                            """
                            INSERT INTO validated.orders (
                                order_id, customer_id, merchant_id, created_at, order_status,
                                currency, subtotal_amount, delivery_fee, discount_amount,
                                total_amount, quality_run_id
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                ord_data["order_id"], ord_data["customer_id"], ord_data["merchant_id"],
                                ord_data["created_at"], ord_data["order_status"], ord_data["currency"],
                                ord_data["subtotal_amount"], ord_data["delivery_fee"], ord_data["discount_amount"],
                                ord_data["total_amount"], run_id,
                            ),
                        )

                    for it_data in res["accepted_items"].values():
                        cur.execute(
                            """
                            INSERT INTO validated.order_items (
                                order_item_id, order_id, product_id, quantity, unit_price,
                                line_discount, line_total, currency, quality_run_id
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                it_data["order_item_id"], it_data["order_id"], it_data["product_id"],
                                it_data["quantity"], it_data["unit_price"], it_data["line_discount"],
                                it_data["line_total"], it_data["currency"], run_id,
                            ),
                        )

                    raw_event_by_key = {dec.business_key: dec.payload for dec in res["event_decisions"] if dec.decision == "accepted" and dec.business_key}
                    for ev_key, ev_data in res["accepted_events"].items():
                        cur.execute(
                            """
                            INSERT INTO validated.delivery_events (
                                event_id, delivery_id, order_id, event_type, occurred_at,
                                available_at, courier_id, service_zone_id, payload_version,
                                payload, quality_run_id
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                            """,
                            (
                                ev_data["event_id"], ev_data["delivery_id"], ev_data["order_id"],
                                ev_data["event_type"], ev_data["occurred_at"], ev_data["available_at"],
                                ev_data["courier_id"], ev_data["service_zone_id"], ev_data["payload_version"],
                                json.dumps(raw_event_by_key.get(ev_key, {}), ensure_ascii=False, default=str), run_id,
                            ),
                        )

                cur.execute("UPDATE quality.runs SET status = %s, finished_at = clock_timestamp() WHERE run_id = %s", (res["status"], run_id))
                if fail_before_commit:
                    raise RuntimeError("INJECTED_BEFORE_COMMIT")
            conn.commit()
    except Exception as exc:
        err_code = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        with psycopg.connect(dsn) as conn:
            conn.execute("UPDATE quality.runs SET status = 'FAILED', finished_at = clock_timestamp(), error_code = %s WHERE run_id = %s", (err_code, run_id))
            conn.commit()
        return 1, {"run_id": str(run_id), "status": "FAILED", "error_code": err_code, "report_path": "docs/lab05/results.md"}

    def summarize(decs: list[RowDecision]) -> dict[str, int]:
        return {
            "input": len(decs),
            "accepted": sum(1 for d in decs if d.decision == "accepted"),
            "rejected": sum(1 for d in decs if d.decision == "rejected"),
            "duplicate": sum(1 for d in decs if d.decision == "duplicate"),
        }

    return 0, {
        "run_id": str(run_id),
        "status": res["status"],
        "scope": scope,
        "report_path": "docs/lab05/results.md",
        "counts": {"orders": summarize(res["order_decisions"]), "items": summarize(res["item_decisions"]), "events": summarize(res["event_decisions"])},
        "warnings": {"Q09": res["rule_counts"]["Q09"][1], "Q10": res["rule_counts"]["Q10"][1]},
    }
