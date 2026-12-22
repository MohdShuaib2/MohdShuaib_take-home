"""Data cleaning, aggregation, and insight helpers for Service Pulse."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = ("date", "service", "region", "requests", "errors", "p95_ms", "cost_usd")
DEFAULT_DATA_PATH = Path(__file__).resolve().parent / "service-usage.json"

# Automated 7-day vs preceding 7-day comparison settings.
COMPARISON_WINDOW_DAYS = 7
MIN_COMPARISON_COVERAGE_DAYS = 5

# Transparent status thresholds for the service performance table.
CRITICAL_DELTA_PP = 0.50
CRITICAL_ERROR_RATE_PCT = 2.00
WARNING_DELTA_PP = 0.10
WARNING_ERROR_RATE_PCT = 0.75


def normalize_service_name(raw_name: Any) -> str:
    """Normalize a service name using strip and lowercase."""
    if not isinstance(raw_name, str):
        return ""
    return raw_name.strip().lower()


def parse_iso_date(value: Any) -> date | None:
    """Parse a YYYY-MM-DD date string, returning None if invalid."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) != 10:
        return None
    try:
        parsed = date.fromisoformat(text)
        return parsed if parsed.isoformat() == text else None
    except ValueError:
        return None


def to_finite_number(value: Any) -> float | None:
    """Convert a non-boolean numeric value to float, rejecting NaN/Inf/invalid."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    if isinstance(value, str):
        try:
            num = float(value.strip())
            return num if math.isfinite(num) else None
        except ValueError:
            return None
    return None


def to_non_negative_int(value: Any) -> int | None:
    """Parse a non-negative integer count (requests or errors)."""
    num = to_finite_number(value)
    if num is None or num < 0 or not num.is_integer():
        return None
    return int(num)


def calculate_weighted_error_rate(errors: float | int, requests: float | int) -> float | None:
    """Return weighted error rate percentage: (errors / requests) * 100."""
    if requests is None or requests <= 0:
        return None
    return (float(errors) / float(requests)) * 100.0


def format_date_range_label(start_str: str | None, end_str: str | None) -> str:
    """Format ISO dates into a readable label such as 'October 1–30, 2026'."""
    start = parse_iso_date(start_str)
    end = parse_iso_date(end_str)
    if not start or not end:
        return "No dates available"
    if start == end:
        return f"{start.strftime('%B')} {start.day}, {start.year}"
    if start.year == end.year and start.month == end.month:
        return f"{start.strftime('%B')} {start.day}\u2013{end.day}, {start.year}"
    if start.year == end.year:
        return f"{start.strftime('%B')} {start.day} \u2013 {end.strftime('%B')} {end.day}, {start.year}"
    return f"{start.strftime('%B')} {start.day}, {start.year} \u2013 {end.strftime('%B')} {end.day}, {end.year}"


def format_short_range(start: date, end: date) -> str:
    """Format compact comparison window label like 'Oct 17–23'."""
    if start.year == end.year and start.month == end.month:
        return f"{start.strftime('%b')} {start.day}\u2013{end.day}"
    return f"{start.strftime('%b')} {start.day}\u2013{end.strftime('%b')} {end.day}"


def load_raw_records(path: Path | str = DEFAULT_DATA_PATH) -> list[dict[str, Any]]:
    """Load the original JSON dataset without modifying it."""
    data_path = Path(path)
    with data_path.open("r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, list):
        raise ValueError("Expected top-level JSON array of service usage records.")
    return raw


def clean_dataset(raw_records: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate, normalize, deduplicate, and audit service usage records.

    Cleaning rules:
    1. Normalize service names using strip() and lower().
    2. Remove exact duplicate records only (after service normalization).
    3. Preserve conflicting non-identical observations for the same (date, service)
       and flag them for review.
    4. Never replace missing (date, service) observations with zero; flag them.
    5. Exclude null/invalid latency values only from latency calculations.
    6. Exclude negative costs from valid spend totals while preserving other fields.
    7. Never modify the original dataset objects.
    """
    issues: list[dict[str, Any]] = []
    normalized_candidates: list[dict[str, Any]] = []

    normalization_changes: list[dict[str, Any]] = []
    invalid_records_skipped = 0

    for idx, row in enumerate(raw_records):
        if not isinstance(row, dict):
            invalid_records_skipped += 1
            issues.append(
                {
                    "id": f"invalid-row-{idx}",
                    "type": "invalid_record",
                    "severity": "warning",
                    "title": "Non-object record skipped",
                    "service": None,
                    "date": None,
                    "description": f"Row {idx} was not a JSON object and could not be processed.",
                    "handling": "Skipped during ingestion; original file remains unchanged.",
                    "details": {"row_index": idx},
                }
            )
            continue

        raw_date = row.get("date")
        parsed_date = parse_iso_date(raw_date)
        raw_service = row.get("service")
        service = normalize_service_name(raw_service)

        if parsed_date is None or not service:
            invalid_records_skipped += 1
            issues.append(
                {
                    "id": f"invalid-key-{idx}",
                    "type": "invalid_record",
                    "severity": "warning",
                    "title": "Record missing valid date or service",
                    "service": service or None,
                    "date": raw_date if isinstance(raw_date, str) else None,
                    "description": f"Row {idx} is missing a valid ISO date or service name.",
                    "handling": "Skipped from aggregations; original file remains unchanged.",
                    "details": {"row_index": idx, "raw_date": raw_date, "raw_service": raw_service},
                }
            )
            continue

        date_str = parsed_date.isoformat()
        if isinstance(raw_service, str) and raw_service != service:
            normalization_changes.append(
                {"date": date_str, "raw_service": raw_service, "normalized_service": service}
            )

        raw_region = row.get("region")
        region = raw_region.strip() if isinstance(raw_region, str) and raw_region.strip() else "unknown"

        requests_val = to_non_negative_int(row.get("requests"))
        errors_val = to_non_negative_int(row.get("errors"))
        requests_invalid = requests_val is None
        errors_invalid = errors_val is None

        if requests_invalid:
            issues.append(
                {
                    "id": f"invalid-requests-{date_str}-{service}-{idx}",
                    "type": "invalid_numeric",
                    "severity": "warning",
                    "title": f"Invalid requests count for {service}",
                    "service": service,
                    "date": date_str,
                    "description": f"Requests value {row.get('requests')!r} on {date_str} is not a non-negative integer.",
                    "handling": "Treated as missing (0 excluded from counts) while keeping other fields.",
                    "details": {"raw_value": row.get("requests")},
                }
            )
        if errors_invalid:
            issues.append(
                {
                    "id": f"invalid-errors-{date_str}-{service}-{idx}",
                    "type": "invalid_numeric",
                    "severity": "warning",
                    "title": f"Invalid errors count for {service}",
                    "service": service,
                    "date": date_str,
                    "description": f"Errors value {row.get('errors')!r} on {date_str} is not a non-negative integer.",
                    "handling": "Treated as missing while keeping other fields.",
                    "details": {"raw_value": row.get("errors")},
                }
            )

        raw_p95 = row.get("p95_ms")
        p95_num = to_finite_number(raw_p95)
        if raw_p95 is None or p95_num is None or p95_num < 0:
            p95_ms: float | None = None
            p95_valid = False
        else:
            p95_ms = int(p95_num) if p95_num.is_integer() else round(p95_num, 2)
            p95_valid = True

        raw_cost = row.get("cost_usd")
        cost_num = to_finite_number(raw_cost)
        cost_is_negative = cost_num is not None and cost_num < 0
        cost_is_valid = cost_num is not None and cost_num >= 0
        cost_value = round(cost_num, 2) if cost_num is not None else None
        valid_cost = round(cost_num, 2) if cost_is_valid and cost_num is not None else None

        normalized_candidates.append(
            {
                "date": date_str,
                "service": service,
                "raw_service": raw_service,
                "region": region,
                "requests": requests_val if requests_val is not None else 0,
                "requests_valid": not requests_invalid,
                "errors": errors_val if errors_val is not None else 0,
                "errors_valid": not errors_invalid,
                "p95_ms": p95_ms,
                "p95_valid": p95_valid,
                "raw_p95_ms": raw_p95,
                "cost_usd": cost_value,
                "valid_cost_usd": valid_cost,
                "cost_valid": cost_is_valid,
                "cost_negative": cost_is_negative,
                "raw_cost_usd": raw_cost,
                "is_conflict": False,
            }
        )

    # Step 2: Remove exact duplicates only (after normalizing service names).
    seen_signatures: set[tuple[Any, ...]] = set()
    retained: list[dict[str, Any]] = []
    removed_duplicates: list[dict[str, Any]] = []

    for rec in normalized_candidates:
        signature = (
            rec["date"],
            rec["service"],
            rec["region"],
            rec["requests"],
            rec["requests_valid"],
            rec["errors"],
            rec["errors_valid"],
            rec["p95_ms"],
            rec["cost_usd"],
        )
        if signature in seen_signatures:
            removed_duplicates.append(rec)
            continue
        seen_signatures.add(signature)
        retained.append(rec)

    if normalization_changes:
        for change in normalization_changes:
            issues.append(
                {
                    "id": f"norm-{change['date']}-{change['normalized_service']}",
                    "type": "service_normalization",
                    "severity": "info",
                    "title": f"Normalized service name '{change['raw_service']}'",
                    "service": change["normalized_service"],
                    "date": change["date"],
                    "description": (
                        f"Record on {change['date']} used service name '{change['raw_service']}' "
                        f"instead of '{change['normalized_service']}'."
                    ),
                    "handling": "Normalized via strip() and lower() before duplicate and conflict checks.",
                    "details": change,
                }
            )

    for dup in removed_duplicates:
        issues.append(
            {
                "id": f"dup-{dup['date']}-{dup['service']}",
                "type": "exact_duplicate",
                "severity": "info",
                "title": f"Removed exact duplicate for {dup['service']}",
                "service": dup["service"],
                "date": dup["date"],
                "description": (
                    f"Duplicate record on {dup['date']} ({dup['region']}): "
                    f"{dup['requests']:,} requests, {dup['errors']:,} errors, "
                    f"P95 {dup['p95_ms']} ms, cost ${dup['cost_usd']:.2f}."
                    if dup["cost_usd"] is not None
                    else f"Duplicate record on {dup['date']} ({dup['region']})."
                ),
                "handling": "Removed identical copy so it is not double-counted in totals.",
                "details": {
                    "region": dup["region"],
                    "requests": dup["requests"],
                    "errors": dup["errors"],
                    "p95_ms": dup["p95_ms"],
                    "cost_usd": dup["cost_usd"],
                },
            }
        )

    # Step 3: Group by (date, service) to preserve and flag conflicting observations.
    by_service_day: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in retained:
        by_service_day[(rec["date"], rec["service"])].append(rec)

    all_services = sorted({rec["service"] for rec in retained})
    all_dates = sorted({rec["date"] for rec in retained})

    # Include gaps where no service reported anything.
    if all_dates:
        all_dates = _calendar_dates(date.fromisoformat(all_dates[0]), date.fromisoformat(all_dates[-1]))
    missing_by_date: dict[str, list[str]] = defaultdict(list)
    for dt in all_dates:
        for svc in all_services:
            if (dt, svc) not in by_service_day:
                missing_by_date[dt].append(svc)

    for (dt, svc), recs in sorted(by_service_day.items()):
        if len(recs) > 1:
            for r in recs:
                r["is_conflict"] = True
            missing_same_day = missing_by_date.get(dt, [])
            summaries = [
                (
                    f"#{i + 1}: {r['requests']:,} req, {r['errors']:,} err, "
                    f"P95 {r['p95_ms'] if r['p95_ms'] is not None else 'null'} ms, "
                    f"cost ${r['cost_usd']:.2f}"
                    if r["cost_usd"] is not None
                    else f"#{i + 1}: {r['requests']:,} req, {r['errors']:,} err"
                )
                for i, r in enumerate(recs)
            ]
            ambiguity_note = (
                f" Note: {', '.join(missing_same_day)} is missing on {dt}, "
                "so one record may be mislabeled, but neither row has been reassigned."
                if missing_same_day
                else ""
            )
            issues.append(
                {
                    "id": f"conflict-{dt}-{svc}",
                    "type": "conflicting_observation",
                    "severity": "warning",
                    "title": f"Conflicting observations for {svc} on {dt}",
                    "service": svc,
                    "date": dt,
                    "description": (
                        f"Found {len(recs)} non-identical records for {svc} on {dt} "
                        f"({'; '.join(summaries)}).{ambiguity_note}"
                    ),
                    "handling": (
                        "Both observations are retained in totals as required; ambiguity is disclosed "
                        "until source logs confirm which record belongs where."
                    ),
                    "details": {
                        "count": len(recs),
                        "records": [
                            {
                                "raw_service": r["raw_service"],
                                "region": r["region"],
                                "requests": r["requests"],
                                "errors": r["errors"],
                                "p95_ms": r["p95_ms"],
                                "cost_usd": r["cost_usd"],
                            }
                            for r in recs
                        ],
                        "missing_services_same_day": missing_same_day,
                    },
                }
            )

    # Step 4: Flag missing (date, service) observations without zero-filling.
    for dt in sorted(missing_by_date.keys()):
        for svc in sorted(missing_by_date[dt]):
            issues.append(
                {
                    "id": f"missing-{dt}-{svc}",
                    "type": "missing_observation",
                    "severity": "warning",
                    "title": f"Missing data for {svc} on {dt}",
                    "service": svc,
                    "date": dt,
                    "description": f"No observation was recorded for {svc} on {dt}.",
                    "handling": (
                        "Left unpopulated (never replaced with zero) so error rates and trend lines "
                        "are not artificially skewed."
                    ),
                    "details": {"service": svc, "date": dt},
                }
            )

    # Step 5: Flag null/invalid latency and negative/invalid cost entries.
    for rec in retained:
        if not rec["p95_valid"]:
            issues.append(
                {
                    "id": f"null-latency-{rec['date']}-{rec['service']}",
                    "type": "missing_latency",
                    "severity": "info",
                    "title": f"Missing P95 latency for {rec['service']} on {rec['date']}",
                    "service": rec["service"],
                    "date": rec["date"],
                    "description": (
                        f"Field p95_ms was {rec['raw_p95_ms']!r} for {rec['service']} on "
                        f"{rec['date']} ({rec['region']})."
                    ),
                    "handling": (
                        "Excluded only from latency calculations; requests, errors, and valid cost "
                        "remain included in totals."
                    ),
                    "details": {
                        "region": rec["region"],
                        "requests": rec["requests"],
                        "errors": rec["errors"],
                        "raw_p95_ms": rec["raw_p95_ms"],
                    },
                }
            )

        if rec["cost_negative"]:
            issues.append(
                {
                    "id": f"negative-cost-{rec['date']}-{rec['service']}",
                    "type": "negative_cost",
                    "severity": "warning",
                    "title": f"Negative cost entry for {rec['service']} on {rec['date']}",
                    "service": rec["service"],
                    "date": rec["date"],
                    "description": (
                        f"Reported cost_usd was ${rec['cost_usd']:.2f} for {rec['service']} on "
                        f"{rec['date']} ({rec['region']}). Possible billing credit or invalid entry."
                    ),
                    "handling": (
                        "Excluded from valid spend totals while preserving requests, errors, and latency."
                    ),
                    "details": {
                        "region": rec["region"],
                        "requests": rec["requests"],
                        "errors": rec["errors"],
                        "p95_ms": rec["p95_ms"],
                        "cost_usd": rec["cost_usd"],
                    },
                }
            )
        elif not rec["cost_valid"]:
            issues.append(
                {
                    "id": f"invalid-cost-{rec['date']}-{rec['service']}",
                    "type": "invalid_numeric",
                    "severity": "warning",
                    "title": f"Invalid cost entry for {rec['service']} on {rec['date']}",
                    "service": rec["service"],
                    "date": rec["date"],
                    "description": f"Reported cost_usd was {rec['raw_cost_usd']!r}.",
                    "handling": "Excluded from valid spend totals while preserving other fields.",
                    "details": {"raw_cost_usd": rec["raw_cost_usd"]},
                }
            )

    # Sort issues: warnings first, then info; chronological within severity.
    severity_order = {"warning": 0, "info": 1}
    issues.sort(key=lambda item: (severity_order.get(item["severity"], 2), item["date"] or "", item["service"] or ""))

    total_requests = sum(r["requests"] for r in retained)
    total_errors = sum(r["errors"] for r in retained)
    weighted_rate = calculate_weighted_error_rate(total_errors, total_requests)
    valid_spend = round(sum(r["valid_cost_usd"] for r in retained if r["valid_cost_usd"] is not None), 2)

    date_start = all_dates[0] if all_dates else None
    date_end = all_dates[-1] if all_dates else None

    summary = {
        "original_records": len(raw_records),
        "retained_records": len(retained),
        "removed_duplicates": len(removed_duplicates),
        "invalid_records_skipped": invalid_records_skipped,
        "distinct_service_days": len(by_service_day),
        "normalized_services": len(all_services),
        "total_requests": total_requests,
        "total_errors": total_errors,
        "weighted_error_rate": round(weighted_rate, 4) if weighted_rate is not None else None,
        "valid_spend_usd": valid_spend,
        "date_range": {
            "start": date_start,
            "end": date_end,
            "label": format_date_range_label(date_start, date_end),
            "days": len(all_dates),
        },
        "conflict_count": sum(1 for item in issues if item["type"] == "conflicting_observation"),
        "missing_observation_count": sum(1 for item in issues if item["type"] == "missing_observation"),
        "missing_latency_count": sum(1 for item in issues if item["type"] == "missing_latency"),
        "negative_cost_count": sum(1 for item in issues if item["type"] == "negative_cost"),
        "normalization_count": sum(1 for item in issues if item["type"] == "service_normalization"),
        "issue_count": len(issues),
    }

    return {
        "records": retained,
        "issues": issues,
        "summary": summary,
        "available_services": all_services,
        "available_dates": all_dates,
        "date_range": summary["date_range"],
    }


def validate_and_filter(
    cleaned: dict[str, Any],
    service: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Validate query parameters and return filtered records plus active filter metadata.

    Raises:
        ValueError: For invalid date formats or inverted date ranges.
        LookupError: For unknown service names.
    """
    available_services: list[str] = cleaned["available_services"]
    dataset_start = parse_iso_date(cleaned["date_range"]["start"])
    dataset_end = parse_iso_date(cleaned["date_range"]["end"])

    norm_service: str | None = None
    if service is not None and service.strip():
        candidate = normalize_service_name(service)
        if candidate != "all":
            if candidate not in available_services:
                raise LookupError(f"Unknown service '{service.strip()}'.")
            norm_service = candidate

    parsed_start: date | None = None
    if start_date is not None and start_date.strip():
        parsed_start = parse_iso_date(start_date)
        if parsed_start is None:
            raise ValueError(f"Invalid start_date '{start_date}'. Use YYYY-MM-DD format.")

    parsed_end: date | None = None
    if end_date is not None and end_date.strip():
        parsed_end = parse_iso_date(end_date)
        if parsed_end is None:
            raise ValueError(f"Invalid end_date '{end_date}'. Use YYYY-MM-DD format.")

    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise ValueError("Invalid date range: start_date cannot be after end_date.")

    effective_start = parsed_start or dataset_start
    effective_end = parsed_end or dataset_end

    filtered: list[dict[str, Any]] = []
    for rec in cleaned["records"]:
        if norm_service and rec["service"] != norm_service:
            continue
        rec_date = parse_iso_date(rec["date"])
        if rec_date is None:
            continue
        if effective_start and rec_date < effective_start:
            continue
        if effective_end and rec_date > effective_end:
            continue
        filtered.append(rec)

    filter_meta = {
        "service": norm_service,
        "start_date": effective_start.isoformat() if effective_start else None,
        "end_date": effective_end.isoformat() if effective_end else None,
        "start_date_param": parsed_start.isoformat() if parsed_start else None,
        "end_date_param": parsed_end.isoformat() if parsed_end else None,
    }
    return filtered, filter_meta


def _calendar_dates(start: date, end: date) -> list[str]:
    """Return all ISO date strings between start and end inclusive."""
    return [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]


def compute_insight(
    records: list[dict[str, Any]],
    selected_services: list[str],
    reference_end_date: date | None,
) -> dict[str, Any]:
    """Compare the latest 7 days against the preceding 7 days in the selected range.

    Always anchors to the selected dataset end date (never the system clock).
    """
    if reference_end_date is None or not records:
        return {
            "status": "insufficient_data",
            "title": "No data available for comparison",
            "summary": "Select a date range with recorded service activity to evaluate 7-day trends.",
            "recommendation": "Reset filters to inspect the full 30-day dataset.",
            "service": None,
            "windows": None,
            "metrics": None,
            "comparisons": [],
            "disclosures": [],
        }

    recent_end = reference_end_date
    recent_start = recent_end - timedelta(days=COMPARISON_WINDOW_DAYS - 1)
    prev_end = recent_start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=COMPARISON_WINDOW_DAYS - 1)

    windows = {
        "recent": {
            "start": recent_start.isoformat(),
            "end": recent_end.isoformat(),
            "label": format_short_range(recent_start, recent_end),
        },
        "previous": {
            "start": prev_start.isoformat(),
            "end": prev_end.isoformat(),
            "label": format_short_range(prev_start, prev_end),
        },
    }

    by_svc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_svc[rec["service"]].append(rec)

    comparisons: list[dict[str, Any]] = []
    insufficient_services: list[str] = []
    disclosures: list[str] = []

    for svc in sorted(selected_services):
        svc_recs = by_svc.get(svc, [])
        recent_recs = [
            r for r in svc_recs if recent_start.isoformat() <= r["date"] <= recent_end.isoformat()
        ]
        prev_recs = [
            r for r in svc_recs if prev_start.isoformat() <= r["date"] <= prev_end.isoformat()
        ]

        recent_days = len({r["date"] for r in recent_recs})
        prev_days = len({r["date"] for r in prev_recs})
        recent_req = sum(r["requests"] for r in recent_recs)
        recent_err = sum(r["errors"] for r in recent_recs)
        prev_req = sum(r["requests"] for r in prev_recs)
        prev_err = sum(r["errors"] for r in prev_recs)

        recent_rate = calculate_weighted_error_rate(recent_err, recent_req)
        prev_rate = calculate_weighted_error_rate(prev_err, prev_req)

        recent_p95_vals = [r["p95_ms"] for r in recent_recs if r["p95_valid"] and r["p95_ms"] is not None]
        prev_p95_vals = [r["p95_ms"] for r in prev_recs if r["p95_valid"] and r["p95_ms"] is not None]
        recent_peak_p95 = max(recent_p95_vals) if recent_p95_vals else None
        prev_peak_p95 = max(prev_p95_vals) if prev_p95_vals else None

        has_conflict = any(r["is_conflict"] for r in recent_recs + prev_recs)
        has_adequate_coverage = (
            recent_days >= MIN_COMPARISON_COVERAGE_DAYS
            and prev_days >= MIN_COMPARISON_COVERAGE_DAYS
            and recent_rate is not None
            and prev_rate is not None
        )

        delta_pp = (recent_rate - prev_rate) if (recent_rate is not None and prev_rate is not None) else None

        entry = {
            "service": svc,
            "adequate_coverage": has_adequate_coverage,
            "recent_days": recent_days,
            "previous_days": prev_days,
            "recent_records": len(recent_recs),
            "previous_records": len(prev_recs),
            "recent_requests": recent_req,
            "recent_errors": recent_err,
            "previous_requests": prev_req,
            "previous_errors": prev_err,
            "recent_error_rate": round(recent_rate, 4) if recent_rate is not None else None,
            "previous_error_rate": round(prev_rate, 4) if prev_rate is not None else None,
            "delta_pp": round(delta_pp, 4) if delta_pp is not None else None,
            "recent_peak_p95_ms": recent_peak_p95,
            "previous_peak_p95_ms": prev_peak_p95,
            "has_conflict": has_conflict,
        }
        comparisons.append(entry)

        if not has_adequate_coverage:
            insufficient_services.append(
                f"{svc} ({prev_days}/7 preceding days, {recent_days}/7 recent days)"
            )
        else:
            if prev_days < COMPARISON_WINDOW_DAYS or recent_days < COMPARISON_WINDOW_DAYS:
                disclosures.append(
                    f"{svc} has partial coverage ({prev_days}/7 days in {windows['previous']['label']}, "
                    f"{recent_days}/7 days in {windows['recent']['label']})."
                )
            if has_conflict:
                disclosures.append(
                    f"{svc} includes conflicting duplicate-key observations within the comparison window; "
                    "both observations are retained in totals."
                )

    eligible = [c for c in comparisons if c["adequate_coverage"] and c["delta_pp"] is not None]
    eligible.sort(key=lambda c: c["delta_pp"], reverse=True)

    if not eligible:
        return {
            "status": "insufficient_data",
            "title": "Insufficient data for 7-day comparison",
            "summary": (
                f"Comparing {windows['previous']['label']} vs {windows['recent']['label']} requires at least "
                f"{MIN_COMPARISON_COVERAGE_DAYS} observed days in each 7-day window. "
                "Expand the selected date range to at least 14 days for a reliable trend alert."
            ),
            "recommendation": "Widen the date range to review week-over-week reliability changes.",
            "service": None,
            "windows": windows,
            "metrics": None,
            "comparisons": comparisons,
            "disclosures": disclosures + (
                [f"Insufficient coverage for: {', '.join(insufficient_services)}."]
                if insufficient_services
                else []
            ),
        }

    if insufficient_services:
        disclosures.append(
            f"Excluded from ranking due to insufficient data: {', '.join(insufficient_services)}."
        )

    top = eligible[0]
    delta = top["delta_pp"]
    prev_rate_val = top["previous_error_rate"]
    recent_rate_val = top["recent_error_rate"]

    if delta >= CRITICAL_DELTA_PP:
        status = "critical"
    elif delta >= WARNING_DELTA_PP:
        status = "warning"
    else:
        status = "healthy"

    if delta > 0:
        latency_clause = ""
        if top["previous_peak_p95_ms"] is not None and top["recent_peak_p95_ms"] is not None:
            latency_clause = (
                f" Peak reported daily P95 latency moved from {top['previous_peak_p95_ms']:,} ms "
                f"to {top['recent_peak_p95_ms']:,} ms."
            )
        title = f"{top['service']} error rate increased by {delta:.2f} percentage points"
        summary = (
            f"From {windows['previous']['label']} to {windows['recent']['label']}, "
            f"{top['service']} weighted error rate rose from {prev_rate_val:.2f}% "
            f"to {recent_rate_val:.2f}% (+{delta:.2f} pp).{latency_clause}"
        )
        recommendation = (
            f"Investigate recent deployments, upstream or downstream dependency failures, "
            f"and traffic or query-pattern changes affecting {top['service']}. "
            "Root cause is not confirmed from aggregated daily metrics alone."
        )
    else:
        title = "No error-rate deterioration detected"
        summary = (
            f"Across {len(eligible)} service(s) with adequate coverage between "
            f"{windows['previous']['label']} and {windows['recent']['label']}, "
            f"weighted error rates remained flat or improved (largest shift: "
            f"{top['service']} at {delta:+.2f} pp)."
        )
        recommendation = (
            "Continue routine monitoring and check the data quality notes below for any "
            "missing or conflicting observations."
        )

    return {
        "status": status,
        "title": title,
        "summary": summary,
        "recommendation": recommendation,
        "service": top["service"],
        "windows": windows,
        "metrics": top,
        "comparisons": eligible + [c for c in comparisons if not c["adequate_coverage"]],
        "disclosures": disclosures,
    }


def _classify_service_status(
    error_rate: float | None,
    delta_pp: float | None,
    has_adequate_coverage: bool,
    has_conflict: bool,
) -> str:
    """Assign a simple, transparent status indicator for each service."""
    if (has_adequate_coverage and delta_pp is not None and delta_pp >= CRITICAL_DELTA_PP) or (
        error_rate is not None and error_rate >= CRITICAL_ERROR_RATE_PCT
    ):
        return "critical"
    if (
        (has_adequate_coverage and delta_pp is not None and delta_pp >= WARNING_DELTA_PP)
        or (error_rate is not None and error_rate >= WARNING_ERROR_RATE_PCT)
        or has_conflict
    ):
        return "warning"
    return "healthy"


def build_dashboard(
    cleaned: dict[str, Any],
    service: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Build the complete dashboard response for the requested filters."""
    filtered, filter_meta = validate_and_filter(cleaned, service, start_date, end_date)

    eff_start = parse_iso_date(filter_meta["start_date"])
    eff_end = parse_iso_date(filter_meta["end_date"])

    selected_services = [filter_meta["service"]] if filter_meta["service"] else list(cleaned["available_services"])
    selected_date_list = _calendar_dates(eff_start, eff_end) if (eff_start and eff_end) else []

    # Filter data quality issues to match active filters.
    filtered_issues = []
    for issue in cleaned["issues"]:
        if filter_meta["service"] and issue["service"] and issue["service"] != filter_meta["service"]:
            continue
        if issue["date"]:
            if eff_start and issue["date"] < eff_start.isoformat():
                continue
            if eff_end and issue["date"] > eff_end.isoformat():
                continue
        filtered_issues.append(issue)

    # Empty state handling.
    if not filtered:
        return {
            "is_empty": True,
            "filters": filter_meta,
            "meta": {
                "dataset_date_range": cleaned["date_range"],
                "available_services": cleaned["available_services"],
                "selected_date_label": format_date_range_label(
                    filter_meta["start_date"], filter_meta["end_date"]
                ),
                "comparison_window_days": COMPARISON_WINDOW_DAYS,
                "status_thresholds": {
                    "critical_delta_pp": CRITICAL_DELTA_PP,
                    "critical_error_rate_pct": CRITICAL_ERROR_RATE_PCT,
                    "warning_delta_pp": WARNING_DELTA_PP,
                    "warning_error_rate_pct": WARNING_ERROR_RATE_PCT,
                },
            },
            "summary": {
                "total_requests": 0,
                "total_errors": 0,
                "weighted_error_rate": None,
                "valid_spend_usd": 0.0,
                "retained_records": 0,
                "distinct_service_days": 0,
                "service_count": 0,
                "peak_p95_ms": None,
                "excluded_latency_count": 0,
                "excluded_cost_count": 0,
                "conflict_count": 0,
                "missing_observation_count": sum(
                    1 for i in filtered_issues if i["type"] == "missing_observation"
                ),
            },
            "daily_trends": [
                {
                    "date": dt,
                    "has_data": False,
                    "requests": None,
                    "errors": None,
                    "error_rate": None,
                    "peak_p95_ms": None,
                    "valid_cost_usd": None,
                    "missing_services": selected_services,
                    "has_conflict": False,
                    "record_count": 0,
                }
                for dt in selected_date_list
            ],
            "services": [],
            "insight": compute_insight([], selected_services, eff_end),
            "data_quality": {
                "dataset_summary": cleaned["summary"],
                "filtered_issue_count": len(filtered_issues),
                "issues": filtered_issues,
            },
        }

    # Summary KPIs.
    total_requests = sum(r["requests"] for r in filtered)
    total_errors = sum(r["errors"] for r in filtered)
    weighted_rate = calculate_weighted_error_rate(total_errors, total_requests)
    valid_spend = round(sum(r["valid_cost_usd"] for r in filtered if r["valid_cost_usd"] is not None), 2)
    p95_vals = [r["p95_ms"] for r in filtered if r["p95_valid"] and r["p95_ms"] is not None]
    peak_p95 = max(p95_vals) if p95_vals else None
    distinct_service_days = len({(r["date"], r["service"]) for r in filtered})
    excluded_latency_count = sum(1 for r in filtered if not r["p95_valid"])
    excluded_cost_count = sum(1 for r in filtered if not r["cost_valid"])
    conflict_count = sum(1 for i in filtered_issues if i["type"] == "conflicting_observation")
    missing_obs_count = sum(1 for i in filtered_issues if i["type"] == "missing_observation")

    # Daily trends across the selected calendar range (never fill missing days with zero).
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in filtered:
        by_date[rec["date"]].append(rec)

    daily_trends: list[dict[str, Any]] = []
    for dt in selected_date_list:
        day_recs = by_date.get(dt, [])
        observed_svcs = {r["service"] for r in day_recs}
        missing_svcs = [s for s in selected_services if s not in observed_svcs]
        if not day_recs:
            daily_trends.append(
                {
                    "date": dt,
                    "has_data": False,
                    "requests": None,
                    "errors": None,
                    "error_rate": None,
                    "peak_p95_ms": None,
                    "valid_cost_usd": None,
                    "missing_services": missing_svcs,
                    "has_conflict": False,
                    "record_count": 0,
                }
            )
            continue

        d_req = sum(r["requests"] for r in day_recs)
        d_err = sum(r["errors"] for r in day_recs)
        d_rate = calculate_weighted_error_rate(d_err, d_req)
        d_p95 = [r["p95_ms"] for r in day_recs if r["p95_valid"] and r["p95_ms"] is not None]
        d_cost = round(sum(r["valid_cost_usd"] for r in day_recs if r["valid_cost_usd"] is not None), 2)
        daily_trends.append(
            {
                "date": dt,
                "has_data": True,
                "requests": d_req,
                "errors": d_err,
                "error_rate": round(d_rate, 4) if d_rate is not None else None,
                "peak_p95_ms": max(d_p95) if d_p95 else None,
                "valid_cost_usd": d_cost,
                "missing_services": missing_svcs,
                "has_conflict": any(r["is_conflict"] for r in day_recs),
                "record_count": len(day_recs),
            }
        )

    # Automated 7-day vs preceding 7-day insight anchored to the selected end date.
    insight_anchor = eff_end or parse_iso_date(max(r["date"] for r in filtered))
    insight = compute_insight(filtered, selected_services, insight_anchor)
    comparison_by_service = {c["service"]: c for c in insight["comparisons"]}

    # Per-service performance table.
    by_service: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in filtered:
        by_service[rec["service"]].append(rec)

    service_rows: list[dict[str, Any]] = []
    for svc in sorted(by_service.keys()):
        svc_recs = by_service[svc]
        s_req = sum(r["requests"] for r in svc_recs)
        s_err = sum(r["errors"] for r in svc_recs)
        s_rate = calculate_weighted_error_rate(s_err, s_req)
        s_p95 = [r["p95_ms"] for r in svc_recs if r["p95_valid"] and r["p95_ms"] is not None]
        s_cost = round(sum(r["valid_cost_usd"] for r in svc_recs if r["valid_cost_usd"] is not None), 2)
        observed_dates = {r["date"] for r in svc_recs}
        missing_dates = [dt for dt in selected_date_list if dt not in observed_dates]
        conflict_dates = sorted({r["date"] for r in svc_recs if r["is_conflict"]})
        comp = comparison_by_service.get(svc, {})
        delta_pp = comp.get("delta_pp")
        adequate = bool(comp.get("adequate_coverage"))
        has_conflict = bool(conflict_dates)
        s_status = _classify_service_status(s_rate, delta_pp, adequate, has_conflict)

        service_rows.append(
            {
                "service": svc,
                "requests": s_req,
                "errors": s_err,
                "error_rate": round(s_rate, 4) if s_rate is not None else None,
                "peak_p95_ms": max(s_p95) if s_p95 else None,
                "valid_cost_usd": s_cost,
                "record_count": len(svc_recs),
                "distinct_days": len(observed_dates),
                "missing_days": missing_dates,
                "conflict_days": conflict_dates,
                "excluded_latency_count": sum(1 for r in svc_recs if not r["p95_valid"]),
                "excluded_cost_count": sum(1 for r in svc_recs if not r["cost_valid"]),
                "delta_pp": delta_pp,
                "status": s_status,
            }
        )

    # Sort by error count descending initially.
    service_rows.sort(key=lambda row: (-row["errors"], row["service"]))

    return {
        "is_empty": False,
        "filters": filter_meta,
        "meta": {
            "dataset_date_range": cleaned["date_range"],
            "available_services": cleaned["available_services"],
            "selected_date_label": format_date_range_label(
                filter_meta["start_date"], filter_meta["end_date"]
            ),
            "comparison_window_days": COMPARISON_WINDOW_DAYS,
            "status_thresholds": {
                "critical_delta_pp": CRITICAL_DELTA_PP,
                "critical_error_rate_pct": CRITICAL_ERROR_RATE_PCT,
                "warning_delta_pp": WARNING_DELTA_PP,
                "warning_error_rate_pct": WARNING_ERROR_RATE_PCT,
            },
        },
        "summary": {
            "total_requests": total_requests,
            "total_errors": total_errors,
            "weighted_error_rate": round(weighted_rate, 4) if weighted_rate is not None else None,
            "valid_spend_usd": valid_spend,
            "retained_records": len(filtered),
            "distinct_service_days": distinct_service_days,
            "service_count": len(service_rows),
            "peak_p95_ms": peak_p95,
            "excluded_latency_count": excluded_latency_count,
            "excluded_cost_count": excluded_cost_count,
            "conflict_count": conflict_count,
            "missing_observation_count": missing_obs_count,
        },
        "daily_trends": daily_trends,
        "services": service_rows,
        "insight": insight,
        "data_quality": {
            "dataset_summary": cleaned["summary"],
            "filtered_issue_count": len(filtered_issues),
            "issues": filtered_issues,
        },
    }
