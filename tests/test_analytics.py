"""Unit tests for Service Pulse data cleaning, metrics, filtering, and insights."""

from __future__ import annotations

import copy
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from analytics import (  # noqa: E402
    DEFAULT_DATA_PATH,
    build_dashboard,
    calculate_weighted_error_rate,
    clean_dataset,
    load_raw_records,
    normalize_service_name,
)


def _make_record(
    dt: str,
    service: str = "api",
    region: str = "us-east-1",
    requests: int = 1000,
    errors: int = 10,
    p95_ms: int | float | None = 120,
    cost_usd: float | None = 25.0,
) -> dict:
    return {
        "date": dt,
        "service": service,
        "region": region,
        "requests": requests,
        "errors": errors,
        "p95_ms": p95_ms,
        "cost_usd": cost_usd,
    }


class TestDataCleaningAndMetrics(unittest.TestCase):
    def test_service_normalization(self) -> None:
        self.assertEqual(normalize_service_name("  Payments-API "), "payments-api")
        self.assertEqual(normalize_service_name("SEARCH"), "search")
        self.assertEqual(normalize_service_name(None), "")

        raw = [
            _make_record("2026-10-01", service="  Payments-API "),
            _make_record("2026-10-02", service="payments-api"),
        ]
        snapshot = copy.deepcopy(raw)
        cleaned = clean_dataset(raw)

        # Original input list must never be mutated.
        self.assertEqual(raw, snapshot)
        self.assertEqual(cleaned["available_services"], ["payments-api"])
        self.assertEqual(cleaned["summary"]["normalized_services"], 1)
        self.assertEqual(cleaned["summary"]["normalization_count"], 1)

    def test_exact_duplicate_removal(self) -> None:
        raw = [
            _make_record("2026-10-12", service="payments-api", requests=1000, errors=5, p95_ms=150, cost_usd=10.0),
            _make_record("2026-10-12", service="  Payments-API  ", requests=1000, errors=5, p95_ms=150, cost_usd=10.0),
        ]
        cleaned = clean_dataset(raw)

        self.assertEqual(cleaned["summary"]["original_records"], 2)
        self.assertEqual(cleaned["summary"]["removed_duplicates"], 1)
        self.assertEqual(cleaned["summary"]["retained_records"], 1)
        self.assertEqual(cleaned["summary"]["total_requests"], 1000)
        self.assertTrue(any(i["type"] == "exact_duplicate" for i in cleaned["issues"]))

    def test_conflicting_observations_retained_and_flagged(self) -> None:
        raw = [
            _make_record("2026-10-19", service="payments-api", requests=1000, errors=10, p95_ms=180, cost_usd=95.0),
            _make_record("2026-10-19", service="Payments-API", requests=5000, errors=50, p95_ms=45, cost_usd=145.0),
            _make_record("2026-10-20", service="payments-api", requests=1000, errors=10, p95_ms=175, cost_usd=90.0),
            _make_record("2026-10-20", service="web-gateway", requests=5000, errors=5, p95_ms=42, cost_usd=140.0),
        ]
        cleaned = clean_dataset(raw)

        self.assertEqual(cleaned["summary"]["retained_records"], 4)
        self.assertEqual(cleaned["summary"]["distinct_service_days"], 3)
        self.assertEqual(cleaned["summary"]["conflict_count"], 1)
        self.assertEqual(cleaned["summary"]["missing_observation_count"], 1)

        dashboard = build_dashboard(cleaned, service="payments-api")
        # Both conflicting records remain in totals.
        self.assertEqual(dashboard["summary"]["total_requests"], 7000)
        self.assertEqual(dashboard["summary"]["total_errors"], 70)
        self.assertEqual(dashboard["services"][0]["conflict_days"], ["2026-10-19"])

    def test_missing_latency_excluded_only_from_latency(self) -> None:
        raw = [
            _make_record("2026-10-05", service="media-resize", requests=2000, errors=20, p95_ms=None, cost_usd=50.0),
            _make_record("2026-10-06", service="media-resize", requests=3000, errors=30, p95_ms=410, cost_usd=60.0),
        ]
        cleaned = clean_dataset(raw)
        dashboard = build_dashboard(cleaned)

        self.assertEqual(dashboard["summary"]["total_requests"], 5000)
        self.assertEqual(dashboard["summary"]["total_errors"], 50)
        self.assertEqual(dashboard["summary"]["valid_spend_usd"], 110.0)
        self.assertEqual(dashboard["summary"]["peak_p95_ms"], 410)
        self.assertEqual(dashboard["summary"]["excluded_latency_count"], 1)
        self.assertTrue(any(i["type"] == "missing_latency" for i in cleaned["issues"]))

    def test_negative_cost_excluded_from_spend_other_fields_preserved(self) -> None:
        raw = [
            _make_record("2026-10-09", service="search", requests=1000, errors=20, p95_ms=250, cost_usd=-130.28),
            _make_record("2026-10-10", service="search", requests=1000, errors=10, p95_ms=240, cost_usd=100.00),
        ]
        cleaned = clean_dataset(raw)
        dashboard = build_dashboard(cleaned)

        self.assertEqual(dashboard["summary"]["valid_spend_usd"], 100.00)
        self.assertEqual(dashboard["summary"]["total_requests"], 2000)
        self.assertEqual(dashboard["summary"]["total_errors"], 30)
        self.assertEqual(dashboard["summary"]["peak_p95_ms"], 250)
        self.assertEqual(dashboard["summary"]["excluded_cost_count"], 1)
        self.assertTrue(any(i["type"] == "negative_cost" for i in cleaned["issues"]))

    def test_weighted_error_rate_and_zero_requests(self) -> None:
        # Weighted rate differs significantly from unweighted mean (10% vs 1% simple average = 5.5%).
        raw = [
            _make_record("2026-10-01", service="small", requests=100, errors=10),   # 10%
            _make_record("2026-10-01", service="large", requests=9900, errors=99),  # 1%
        ]
        cleaned = clean_dataset(raw)
        dashboard = build_dashboard(cleaned)
        # (10 + 99) / (100 + 9900) * 100 = 1.09%
        self.assertAlmostEqual(dashboard["summary"]["weighted_error_rate"], 1.09, places=4)

        # Division by zero handling.
        self.assertIsNone(calculate_weighted_error_rate(0, 0))
        self.assertIsNone(calculate_weighted_error_rate(5, 0))

        zero_raw = [_make_record("2026-10-01", service="idle", requests=0, errors=0, p95_ms=None, cost_usd=0.0)]
        zero_dash = build_dashboard(clean_dataset(zero_raw))
        self.assertEqual(zero_dash["summary"]["total_requests"], 0)
        self.assertIsNone(zero_dash["summary"]["weighted_error_rate"])
        self.assertIsNone(zero_dash["services"][0]["error_rate"])

    def test_date_and_service_filtering_and_validation(self) -> None:
        raw = [
            _make_record("2026-10-01", service="alpha", requests=1000, errors=10),
            _make_record("2026-10-02", service="alpha", requests=2000, errors=20),
            _make_record("2026-10-01", service="beta", requests=500, errors=25),
        ]
        cleaned = clean_dataset(raw)

        filtered = build_dashboard(cleaned, service="ALPHA", start_date="2026-10-02", end_date="2026-10-02")
        self.assertEqual(filtered["summary"]["total_requests"], 2000)
        self.assertEqual(filtered["summary"]["service_count"], 1)

        with self.assertRaises(ValueError):
            build_dashboard(cleaned, start_date="2026-10-10", end_date="2026-10-01")
        with self.assertRaises(ValueError):
            build_dashboard(cleaned, start_date="not-a-date")
        with self.assertRaises(LookupError):
            build_dashboard(cleaned, service="nonexistent")

    def test_week_date_rejected(self) -> None:
        cleaned = clean_dataset([_make_record("2026-10-01")])
        with self.assertRaises(ValueError):
            build_dashboard(cleaned, start_date="2026-W40-4")

    def test_missing_whole_day(self) -> None:
        cleaned = clean_dataset([_make_record("2026-10-01"), _make_record("2026-10-03")])
        dashboard = build_dashboard(cleaned)
        self.assertEqual(dashboard["summary"]["missing_observation_count"], 1)
        self.assertIsNone(dashboard["daily_trends"][1]["requests"])

    def test_max_calendar_date_returns_empty_result(self) -> None:
        cleaned = clean_dataset([_make_record("2026-10-01")])
        result = build_dashboard(cleaned, start_date="9999-12-31", end_date="9999-12-31")
        self.assertTrue(result["is_empty"])

    def test_deteriorating_service_detection_synthetic(self) -> None:
        raw = []
        start = date(2026, 10, 1)
        for offset in range(14):
            dt = (start + timedelta(days=offset)).isoformat()
            # Service 'stable' stays at 0.2%.
            raw.append(_make_record(dt, service="stable", requests=10000, errors=20, p95_ms=100))
            # Service 'checkout' jumps from 0.5% to 2.5% in latest 7 days.
            errs = 50 if offset < 7 else 250
            p95 = 200 if offset < 7 else 900
            raw.append(_make_record(dt, service="checkout", requests=10000, errors=errs, p95_ms=p95))

        cleaned = clean_dataset(raw)
        dashboard = build_dashboard(cleaned)
        insight = dashboard["insight"]

        self.assertEqual(insight["status"], "critical")
        self.assertEqual(insight["service"], "checkout")
        self.assertAlmostEqual(insight["metrics"]["previous_error_rate"], 0.5, places=2)
        self.assertAlmostEqual(insight["metrics"]["recent_error_rate"], 2.5, places=2)
        self.assertAlmostEqual(insight["metrics"]["delta_pp"], 2.0, places=2)
        self.assertEqual(insight["metrics"]["previous_peak_p95_ms"], 200)
        self.assertEqual(insight["metrics"]["recent_peak_p95_ms"], 900)

        # Short window discloses insufficient data.
        short = build_dashboard(cleaned, start_date="2026-10-10", end_date="2026-10-14")
        self.assertEqual(short["insight"]["status"], "insufficient_data")


class TestSuppliedDataset(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = load_raw_records(DEFAULT_DATA_PATH)
        cls.cleaned = clean_dataset(cls.raw)
        cls.dashboard = build_dashboard(cls.cleaned)

    def test_expected_dataset_totals(self) -> None:
        summary = self.cleaned["summary"]
        self.assertEqual(summary["original_records"], 241)
        self.assertEqual(summary["retained_records"], 240)
        self.assertEqual(summary["removed_duplicates"], 1)
        self.assertEqual(summary["distinct_service_days"], 239)
        self.assertEqual(summary["normalized_services"], 8)
        self.assertEqual(summary["total_requests"], 44_817_354)
        self.assertEqual(summary["total_errors"], 168_255)
        self.assertAlmostEqual(summary["weighted_error_rate"], 0.3754, places=3)
        self.assertAlmostEqual(summary["valid_spend_usd"], 16860.28, places=2)
        self.assertEqual(summary["date_range"]["start"], "2026-10-01")
        self.assertEqual(summary["date_range"]["end"], "2026-10-30")

    def test_specific_data_quality_flags(self) -> None:
        issue_keys = {(i["type"], i["service"], i["date"]) for i in self.cleaned["issues"]}
        self.assertIn(("service_normalization", "payments-api", "2026-10-19"), issue_keys)
        self.assertIn(("exact_duplicate", "payments-api", "2026-10-12"), issue_keys)
        self.assertIn(("conflicting_observation", "payments-api", "2026-10-19"), issue_keys)
        self.assertIn(("missing_observation", "web-gateway", "2026-10-19"), issue_keys)
        self.assertIn(("missing_latency", "media-resize", "2026-10-05"), issue_keys)
        self.assertIn(("missing_latency", "auth-api", "2026-10-15"), issue_keys)
        self.assertIn(("negative_cost", "search", "2026-10-09"), issue_keys)

    def test_missing_web_gateway_oct19_returns_empty_result(self) -> None:
        empty = build_dashboard(
            self.cleaned,
            service="web-gateway",
            start_date="2026-10-19",
            end_date="2026-10-19",
        )
        self.assertTrue(empty["is_empty"])
        self.assertEqual(empty["summary"]["total_requests"], 0)
        self.assertIsNone(empty["daily_trends"][0]["error_rate"])

    def test_automated_insight_identifies_search(self) -> None:
        insight = self.dashboard["insight"]
        self.assertEqual(insight["service"], "search")
        self.assertEqual(insight["status"], "critical")
        self.assertEqual(insight["windows"]["previous"]["start"], "2026-10-17")
        self.assertEqual(insight["windows"]["previous"]["end"], "2026-10-23")
        self.assertEqual(insight["windows"]["recent"]["start"], "2026-10-24")
        self.assertEqual(insight["windows"]["recent"]["end"], "2026-10-30")
        self.assertAlmostEqual(insight["metrics"]["previous_error_rate"], 0.84, places=2)
        self.assertAlmostEqual(insight["metrics"]["recent_error_rate"], 2.70, places=2)
        self.assertAlmostEqual(insight["metrics"]["delta_pp"], 1.85, places=2)
        self.assertEqual(insight["metrics"]["previous_peak_p95_ms"], 598)
        self.assertEqual(insight["metrics"]["recent_peak_p95_ms"], 1389)

        # Ensure comparison window explicitly discloses partial/conflicting coverage.
        disclosures_text = " ".join(insight["disclosures"])
        self.assertIn("web-gateway", disclosures_text)
        self.assertIn("payments-api", disclosures_text)


if __name__ == "__main__":
    unittest.main()
