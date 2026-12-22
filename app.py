# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "fastapi>=0.115.0,<1.0.0",
#     "uvicorn>=0.30.0,<1.0.0",
# ]
# ///
"""FastAPI backend for the Service Pulse operations dashboard."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from analytics import (
    DEFAULT_DATA_PATH,
    build_dashboard,
    clean_dataset,
    load_raw_records,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="Service Pulse API",
    description="Operations dashboard API for 30-day service reliability and spend monitoring.",
    version="1.0.0",
)

# Load and clean the dataset once at startup; never mutate the original JSON file.
_cleaned_data: dict[str, Any] | None = None
_load_error: str | None = None


def get_cleaned_dataset() -> dict[str, Any]:
    """Return the cleaned dataset, raising HTTP 503 if unavailable."""
    global _cleaned_data, _load_error
    if _cleaned_data is None:
        try:
            raw = load_raw_records(DEFAULT_DATA_PATH)
            _cleaned_data = clean_dataset(raw)
            _load_error = None
        except Exception as exc:  # pragma: no cover - startup safeguard
            _load_error = str(exc)
            raise HTTPException(
                status_code=503,
                detail=f"Dataset unavailable at {DEFAULT_DATA_PATH.name}: {exc}",
            ) from exc
    return _cleaned_data


# Attempt eager load so /api/health immediately reports readiness.
try:
    _cleaned_data = clean_dataset(load_raw_records(DEFAULT_DATA_PATH))
except Exception as exc:  # pragma: no cover - handled gracefully by /api/health
    _load_error = str(exc)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    """Serve the Service Pulse dashboard frontend."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    """Report API and dataset readiness."""
    if _cleaned_data is None:
        return {
            "status": "degraded",
            "dataset_loaded": False,
            "error": _load_error or "Dataset not loaded",
        }
    summary = _cleaned_data["summary"]
    return {
        "status": "ok",
        "dataset_loaded": True,
        "original_records": summary["original_records"],
        "retained_records": summary["retained_records"],
        "services": summary["normalized_services"],
        "date_range": summary["date_range"],
    }


@app.get("/api/services")
def list_services(
    start_date: str | None = Query(default=None, description="Optional start date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Optional end date (YYYY-MM-DD)"),
) -> dict[str, Any]:
    """Return normalized services and basic metrics for the optional date range."""
    cleaned = get_cleaned_dataset()
    try:
        dashboard = build_dashboard(cleaned, start_date=start_date, end_date=end_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "services": dashboard["services"],
        "available_services": cleaned["available_services"],
        "date_range": dashboard["meta"]["dataset_date_range"],
        "filters": dashboard["filters"],
    }


@app.get("/api/dashboard")
def get_dashboard(
    service: str | None = Query(default=None, description="Optional normalized service name"),
    start_date: str | None = Query(default=None, description="Optional start date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Optional end date (YYYY-MM-DD)"),
) -> dict[str, Any]:
    """Return summary KPIs, daily trends, service breakdown, insights, and data quality notes."""
    cleaned = get_cleaned_dataset()
    try:
        return build_dashboard(
            cleaned,
            service=service,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
