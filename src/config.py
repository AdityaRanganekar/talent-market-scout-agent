"""Centralized configuration, constants, FX rates, and environment getters."""

from __future__ import annotations

import os

from dotenv import load_dotenv

# Load local .env overrides when present; safe no-op during offline CI/pytest runs.
load_dotenv()

# ---------------------------------------------------------------------------
# Pipeline & Jobs API constants
# ---------------------------------------------------------------------------
MIN_POSTINGS: int = 15
MAX_RETRIES: int = 2
BATCH_SIZE: int = 35
MAX_CONCURRENCY: int = 3
DESCRIPTION_SNIPPET_CHARS: int = 600
JOBS_API_TIMEOUT_SECONDS: float = 10.0
JOBS_API_RESULTS_PER_PAGE: int = 50

# ---------------------------------------------------------------------------
# Currency & static FX constants
# ---------------------------------------------------------------------------
COUNTRY_CURRENCY_MAP: dict[str, str] = {
    "in": "INR",
    "us": "USD",
    "gb": "GBP",
    "ca": "CAD",
    "au": "AUD",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
    "sg": "SGD",
}

# Static exchange rates into INR used as an INR pivot for deterministic cross-rate conversion
# (e.g., source -> INR -> target currency) without live FX network calls.
STATIC_FX_TO_INR: dict[str, float] = {
    "INR": 1.0,
    "USD": 84.0,
    "GBP": 107.0,
    "EUR": 91.0,
    "CAD": 61.0,
    "AUD": 55.0,
    "SGD": 63.0,
}

# ---------------------------------------------------------------------------
# Confidence thresholds
# ---------------------------------------------------------------------------
HIGH_CONFIDENCE_POSTINGS: int = 30
MEDIUM_CONFIDENCE_POSTINGS: int = 10
HIGH_SALARY_DISCLOSURE_PCT: float = 40.0
MEDIUM_SALARY_DISCLOSURE_PCT: float = 20.0

# ---------------------------------------------------------------------------
# Runtime model & frontend defaults
# ---------------------------------------------------------------------------
PRIMARY_LLM_MODEL: str = os.getenv("PRIMARY_LLM_MODEL") or "gemini-3.5-flash-lite"
FALLBACK_LLM_MODEL: str = os.getenv("FALLBACK_LLM_MODEL") or "gemini-3.1-flash-lite"
FRONTEND_URL: str = os.getenv("FRONTEND_URL") or "http://localhost:5173"


def _read_env(name: str, *, required: bool = False) -> str:
    """Read and strip an environment variable at call time to keep imports offline-safe."""
    value = (os.getenv(name) or "").strip()
    if required and not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def get_google_api_key(*, required: bool = False) -> str:
    """Return the configured Gemini API key (empty string if unset unless required=True)."""
    return _read_env("GOOGLE_API_KEY", required=required)


def get_jobdatalake_api_key(*, required: bool = False) -> str:
    """Return the configured JobDataLake API key (empty string if unset unless required=True)."""
    return _read_env("JOBDATALAKE_API_KEY", required=required)


def get_rapidapi_key(*, required: bool = False) -> str:
    """Return the configured RapidAPI JSearch key (empty string if unset unless required=True)."""
    return _read_env("RAPIDAPI_KEY", required=required)
