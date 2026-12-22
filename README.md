# Service Pulse

A lightweight operations dashboard built to help an operations lead review 30 days of multi-service reliability, latency, and spend in under ten minutes each morning.

## Why These Three KPIs

- **Total Requests** establishes traffic scale so error counts and cost changes can be interpreted in context.
- **Weighted Error Rate** (`total errors / total requests × 100`) measures user-facing reliability without letting low-traffic services distort the overall picture the way an unweighted average would.
- **Valid Spend (USD)** tracks cloud cost while isolating negative/credit entries so billing anomalies do not artificially depress operating spend.

Peak reported daily P95 latency is surfaced in the **Needs Attention** panel, trend tooltips, and service table to pair error spikes with user-perceived slowdowns without crowding the top KPI strip.

## Technology Choices

- **Python FastAPI + Uvicorn** via `uv` inline PEP 723 dependencies (`uv run app.py`) for simple, reproducible one-command startup with no virtual environment setup.
- **Pure Python standard library** in `analytics.py` for data cleaning, aggregation, and automated insights — easy to read, test, and explain.
- **HTML5, CSS3, and vanilla JavaScript** with a dependency-free inline **SVG** trend chart. No database, authentication, React, or build step.
- **Python `unittest`** for automated testing.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) installed and available on `PATH`
- Python 3.11+ (automatically handled by `uv` if needed)
- Windows, macOS, or Linux

## Quick Start

From the project directory, run:

```powershell
uv run app.py
```

Open your browser at:

```text
http://127.0.0.1:8000
```

## API Documentation

All endpoints accept optional query parameters and return JSON.

| Endpoint | Method | Query Parameters | Description |
| --- | --- | --- | --- |
| `/api/health` | `GET` | — | Reports server and dataset readiness, record count, and date range. |
| `/api/services` | `GET` | `start_date`, `end_date` | Lists normalized services with aggregated metrics for the date window. |
| `/api/dashboard` | `GET` | `service`, `start_date`, `end_date` | Returns summary KPIs, daily trends, per-service breakdown, automated 7-day insight, and data quality audit notes. |

Error handling:
- `400 Bad Request`: invalid date format (expected `YYYY-MM-DD`) or `start_date > end_date`
- `404 Not Found`: unknown service name
- `200 OK` with `"is_empty": true`: valid service and date range containing no recorded observations

## Running Tests

```powershell
python -m unittest discover -s tests -v
```

The test suite covers service normalization, exact duplicate removal, conflicting observation retention, missing latency exclusion, negative cost handling, weighted error rate math, zero-request division safety, filtering and validation, supplied dataset reconciliation totals, and automated 7-day deterioration detection.

## Data Quality Decisions

The original `service-usage.json` file is never modified. All cleaning happens in memory inside `analytics.py`:

| Check | Records Affected | Handling & Rationale |
| --- | --- | --- |
| Service name normalization | 1 (`Payments-API` on 2026-10-19) | Normalized with `strip().lower()` before deduplication and grouping. |
| Exact duplicate removal | 1 (`payments-api` on 2026-10-12) | Removed identical copy to avoid double-counting (`241 → 240` retained records). |
| Conflicting observations | 2 (`payments-api` on 2026-10-19) | Both non-identical records are retained in totals and flagged (`239` distinct service-days). Ambiguity is disclosed; neither row is reassigned. |
| Missing observation | 1 (`web-gateway` on 2026-10-19) | Flagged explicitly and never replaced with zero. Trend lines break across missing dates. |
| Null latency | 2 (`media-resize` 2026-10-05, `auth-api` 2026-10-15) | Excluded only from latency calculations; requests, errors, and cost remain included. |
| Negative cost | 1 (`search` on 2026-10-09, `-$130.28`) | Flagged as a possible billing credit or invalid entry and excluded from valid spend totals while preserving other fields. |

Expected reconciled totals for the supplied dataset:
- Original records: **241**
- Retained records: **240**
- Distinct service-days: **239**
- Normalized services: **8**
- Total requests: **44,817,354**
- Total errors: **168,255**
- Weighted error rate: **~0.3754%**
- Valid spend: **$16,860.28**
- Date range: **October 1–30, 2026**

## Main Operational Finding

Comparing the latest seven days in the dataset (**Oct 24–30**) against the preceding seven days (**Oct 17–23**), **`search`** shows the steepest reliability deterioration:

- Weighted error rate rose from **0.84%** to **2.70%** (**+1.85 percentage points**).
- Peak reported daily P95 latency rose from **598 ms** to **1,389 ms**.

Recommended next step: investigate recent deployments, dependency failures, and traffic or query-pattern changes affecting `search`. Aggregated daily metrics alone do not confirm a root cause.

## Assumptions and Limitations

- **Possible mislabeling on Oct 19:** The second `payments-api` row on `2026-10-19` (`Payments-API`, 588,035 requests, P95 46 ms, $147.03) resembles `web-gateway`'s typical daily profile while `web-gateway` is missing on that date. Because source logs are unavailable, both rows remain under `payments-api` and the ambiguity is clearly disclosed.
- **Daily granularity:** Only daily aggregates are provided, so intraday spikes, specific error codes, and exact deployment timestamps cannot be verified.
- **Comparison anchor:** Automated 7-day comparisons anchor to the latest date in the selected range (never the computer's current date) and require at least 5 observed days per 7-day window.
- **Status thresholds:** Table status badges use transparent fixed rules (`critical`: 7d increase ≥ +0.50 pp or overall rate ≥ 2.00%; `warning`: increase ≥ +0.10 pp, overall rate ≥ 0.75%, or conflicting data present).
- **Public repository note:** Confirm you have permission to redistribute `service-usage.json` before pushing it to a public GitHub repository. If excluded locally, place your copy of `service-usage.json` in the repository root alongside `app.py`.

## Future Improvement

Add a drill-down service drawer with paired daily request volume, latency, and cost sparklines plus a JSON/CSV export of the flagged data quality records so an operations lead can hand clean anomaly tickets directly to service owners.

## AI Coding Assistance Note

This project was implemented with assistance from an AI coding agent (Antigravity / Gemini) for scaffolding the FastAPI backend, reusable data cleaning logic, SVG chart frontend, unit tests, and documentation. All dataset figures, edge cases, automated insights, API responses, and UI flows were verified locally by running the test suite and checking live endpoints.
