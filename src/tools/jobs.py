"""Multi-provider Jobs @tool integration (JobDataLake primary, JSearch fallback)."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from langchain_core.tools import tool

from src.config import (
    JOBS_API_RESULTS_PER_PAGE,
    JOBS_API_TIMEOUT_SECONDS,
    get_jobdatalake_api_key,
    get_rapidapi_key,
)

JOBDATALAKE_URL = "https://api.jobdatalake.com/v1/jobs"
# RapidAPI's legacy /search path returns 404 ("Endpoint '/search' does not exist");
# /search-v2 is the active JSearch endpoint returning {"data": {"jobs": [...]}}.
JSEARCH_URL = "https://jsearch.p.rapidapi.com/search-v2"
JSEARCH_HOST = "jsearch.p.rapidapi.com"
_RETRY_BACKOFF_SECONDS: tuple[float, ...] = (1.5, 3.0)

_SALARY_PERIOD_ALIASES: dict[str, str] = {
    "year": "year",
    "yearly": "year",
    "annual": "year",
    "annually": "year",
    "month": "month",
    "monthly": "month",
    "hour": "hour",
    "hourly": "hour",
}


def _to_float(value: Any) -> Optional[float]:
    """Safely coerce numeric salary fields to positive floats, or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _to_iso_datetime(value: Any) -> Optional[str]:
    """Convert epoch seconds/milliseconds or ISO strings into an ISO-8601 UTC string."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = float(value) / 1000.0 if float(value) > 1e11 else float(value)
        return (
            datetime.fromtimestamp(seconds, tz=timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            numeric = float(text)
        except ValueError:
            return text
        return _to_iso_datetime(numeric)
    return None


def _normalize_salary_period(raw_period: Any) -> Optional[str]:
    """Normalize provider salary period labels to 'year', 'month', 'hour', or None."""
    if not isinstance(raw_period, str):
        return None
    return _SALARY_PERIOD_ALIASES.get(raw_period.strip().lower())


def _build_jdl_description(item: dict[str, Any]) -> str:
    """Synthesize a factual description string when JobDataLake list rows omit body text."""
    raw_desc = item.get("description")
    if isinstance(raw_desc, str) and raw_desc.strip():
        return raw_desc.strip()

    parts: list[str] = []
    for label, key in (
        ("Role", "role"),
        ("Function", "job_function"),
        ("Work mode", "remote_type"),
        ("Employment", "employment_type"),
    ):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(f"{label}: {val.strip()}")

    for label, key in (("Seniority", "seniority"), ("Required skills", "required_skills")):
        vals = item.get(key)
        if isinstance(vals, list):
            cleaned = [str(v).strip() for v in vals if v and str(v).strip()]
            if cleaned:
                # Deduplicate while preserving order for concise downstream batch snippets.
                unique = list(dict.fromkeys(cleaned))
                parts.append(f"{label}: {', '.join(unique)}")

    if parts:
        return " | ".join(parts)
    title = str(item.get("title") or "").strip()
    return f"Title: {title}" if title else ""


def _normalize_jobdatalake_posting(item: dict[str, Any]) -> dict[str, Any]:
    """Map a JobDataLake /v1/jobs record into the shared normalized posting schema."""
    locations = item.get("locations")
    if isinstance(locations, list):
        loc_parts = [str(loc).strip() for loc in locations[:3] if loc and str(loc).strip()]
        location_str = ", ".join(loc_parts)
    else:
        location_str = str(item.get("location") or "").strip()
    if not location_str:
        countries = item.get("countries")
        if isinstance(countries, list) and countries:
            location_str = ", ".join(str(c).strip() for c in countries if c)

    # JobDataLake's salary_min_usd / salary_max_usd are reported in thousands of USD/year
    # (e.g., 95 -> $95,000/yr); scale values < 1000 into full annual USD amounts.
    raw_min = _to_float(item.get("salary_min_usd"))
    raw_max = _to_float(item.get("salary_max_usd"))
    if raw_min is not None or raw_max is not None:
        salary_min = raw_min * 1000.0 if (raw_min is not None and raw_min < 1000) else raw_min
        salary_max = raw_max * 1000.0 if (raw_max is not None and raw_max < 1000) else raw_max
        salary_currency: Optional[str] = "USD"
        salary_period: Optional[str] = "year"
    else:
        salary_min = _to_float(item.get("salary_min"))
        salary_max = _to_float(item.get("salary_max"))
        has_sal = salary_min is not None or salary_max is not None
        raw_curr = item.get("salary_currency")
        salary_currency = (
            str(raw_curr).strip().upper()
            if (has_sal and isinstance(raw_curr, str) and raw_curr.strip())
            else None
        )
        salary_period = "year" if has_sal else None

    return {
        "id": str(item.get("id") or item.get("job_handle") or item.get("url") or ""),
        "source": "jobdatalake",
        "title": str(item.get("title") or "").strip(),
        "company": str(item.get("company_name") or item.get("company") or "Unknown").strip()
        or "Unknown",
        "location": location_str,
        "description": _build_jdl_description(item),
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": salary_currency,
        "salary_period": salary_period,
        "created": _to_iso_datetime(item.get("posted_at") or item.get("first_seen_at")),
        "url": item.get("url") if isinstance(item.get("url"), str) else None,
    }


def _normalize_jsearch_posting(item: dict[str, Any]) -> dict[str, Any]:
    """Map a JSearch RapidAPI record into the shared normalized posting schema."""
    loc_parts = [
        str(item.get(field)).strip()
        for field in ("job_city", "job_state", "job_country")
        if item.get(field) and str(item.get(field)).strip()
    ]
    location_str = (
        ", ".join(dict.fromkeys(loc_parts))
        if loc_parts
        else str(item.get("job_location") or "").strip()
    )

    salary_min = _to_float(item.get("job_min_salary"))
    salary_max = _to_float(item.get("job_max_salary"))
    has_sal = salary_min is not None or salary_max is not None
    raw_curr = item.get("job_salary_currency")
    salary_currency = (
        str(raw_curr).strip().upper()
        if (has_sal and isinstance(raw_curr, str) and raw_curr.strip())
        else ("USD" if has_sal and str(item.get("job_country") or "").upper() == "US" else None)
    )
    salary_period = _normalize_salary_period(item.get("job_salary_period")) if has_sal else None

    created = _to_iso_datetime(
        item.get("job_posted_at_datetime_utc") or item.get("job_posted_at_timestamp")
    )

    return {
        "id": str(item.get("job_id") or item.get("job_uid") or item.get("job_apply_link") or ""),
        "source": "jsearch",
        "title": str(item.get("job_title") or "").strip(),
        "company": str(item.get("employer_name") or "Unknown").strip() or "Unknown",
        "location": location_str,
        "description": str(item.get("job_description") or "").strip(),
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": salary_currency,
        "salary_period": salary_period,
        "created": created,
        "url": item.get("job_apply_link") if isinstance(item.get("job_apply_link"), str) else None,
    }


def _request_with_backoff(
    url: str,
    *,
    headers: dict[str, str],
    params: dict[str, Any],
) -> tuple[Optional[Any], Optional[str]]:
    """Execute a GET request with exponential backoff on 429, 5xx, and transport errors."""
    last_error: Optional[str] = None
    with httpx.Client(timeout=JOBS_API_TIMEOUT_SECONDS) as client:
        for attempt in range(len(_RETRY_BACKOFF_SECONDS) + 1):
            try:
                response = client.get(url, headers=headers, params=params)
            except (httpx.TimeoutException, httpx.RequestError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            else:
                status = response.status_code
                if status == 429 or status >= 500:
                    last_error = f"HTTP {status} from {url}"
                elif status >= 400:
                    snippet = response.text.strip().replace("\n", " ")[:180]
                    return None, f"HTTP {status} from {url}: {snippet}"
                else:
                    try:
                        return response.json(), None
                    except ValueError as exc:
                        return None, f"Invalid JSON from {url}: {exc}"

            if attempt < len(_RETRY_BACKOFF_SECONDS):
                time.sleep(_RETRY_BACKOFF_SECONDS[attempt])

    return None, last_error or f"Request failed for {url}"


def _fetch_jobdatalake(
    query: str,
    location: str,
    country_code: str,
    page: int,
    max_days_old: int,
    per_page: int,
) -> tuple[list[dict[str, Any]], Optional[str]]:
    """Fetch and normalize postings from JobDataLake."""
    api_key = get_jobdatalake_api_key()
    if not api_key:
        return [], "JOBDATALAKE_API_KEY is not configured"

    params: dict[str, Any] = {
        "q": query.strip(),
        "per_page": per_page,
        "page": page,
    }
    if location.strip():
        params["location"] = location.strip()
    if country_code.strip():
        params["countries"] = country_code.strip().lower()
    if max_days_old > 0:
        posted_after = (datetime.now(timezone.utc) - timedelta(days=max_days_old)).date().isoformat()
        params["posted_after"] = posted_after

    payload, error = _request_with_backoff(
        JOBDATALAKE_URL,
        headers={"X-API-Key": api_key},
        params=params,
    )
    if error is not None:
        return [], error

    raw_items: Any = []
    if isinstance(payload, dict):
        raw_items = payload.get("jobs") or payload.get("data") or payload.get("results") or []
    elif isinstance(payload, list):
        raw_items = payload

    if not isinstance(raw_items, list):
        return [], "Unexpected JobDataLake response format"

    postings = [_normalize_jobdatalake_posting(item) for item in raw_items if isinstance(item, dict)]
    return postings, None


def _map_date_posted(max_days_old: int) -> str:
    """Map numeric day window to JSearch's discrete date_posted parameter."""
    if max_days_old <= 7:
        return "week"
    if max_days_old <= 30:
        return "month"
    return "all"


def _fetch_jsearch(
    query: str,
    location: str,
    country_code: str,
    page: int,
    max_days_old: int,
) -> tuple[list[dict[str, Any]], Optional[str]]:
    """Fetch and normalize postings from JSearch via RapidAPI."""
    api_key = get_rapidapi_key()
    if not api_key:
        return [], "RAPIDAPI_KEY is not configured"

    search_query = f"{query.strip()} in {location.strip()}" if location.strip() else query.strip()
    params: dict[str, Any] = {
        "query": search_query,
        "page": str(page),
        "num_pages": "1",
        "country": (country_code or "us").strip().lower(),
        "date_posted": _map_date_posted(max_days_old),
    }

    payload, error = _request_with_backoff(
        JSEARCH_URL,
        headers={
            "X-RapidAPI-Key": api_key,
            "X-RapidAPI-Host": JSEARCH_HOST,
        },
        params=params,
    )
    if error is not None:
        return [], error

    raw_items: Any = []
    if isinstance(payload, dict):
        data_field = payload.get("data")
        if isinstance(data_field, dict):
            raw_items = data_field.get("jobs") or []
        elif isinstance(data_field, list):
            raw_items = data_field

    if not isinstance(raw_items, list):
        return [], "Unexpected JSearch response format"

    postings = [_normalize_jsearch_posting(item) for item in raw_items if isinstance(item, dict)]
    return postings, None


@tool
def search_jobs(
    query: str,
    location: str,
    country_code: str = "in",
    page: int = 1,
    max_days_old: int = 30,
    per_page: int = JOBS_API_RESULTS_PER_PAGE,
    prefer_fallback: bool = False,
) -> dict[str, Any]:
    """Search normalized job postings using JobDataLake with automatic JSearch failover.

    Args:
        query: Target job title or search keywords (e.g., "Data Analyst").
        location: City, state, or region name (e.g., "Bangalore", "Texas").
        country_code: Lowercase 2-letter ISO country code (e.g., "in", "us", "gb").
        page: 1-based result page index.
        max_days_old: Maximum posting age filter in days (default 30).
        per_page: Maximum postings requested from the primary provider (default 50).
        prefer_fallback: When True, bypass JobDataLake and query JSearch directly.

    Returns:
        Dictionary containing normalized ``postings``, ``provider_used``
        (``"jobdatalake"``, ``"jsearch"``, or ``"none"``), ``count``, and ``errors``.
    """
    errors: list[str] = []

    if not prefer_fallback:
        jdl_postings, jdl_err = _fetch_jobdatalake(
            query=query,
            location=location,
            country_code=country_code,
            page=page,
            max_days_old=max_days_old,
            per_page=per_page,
        )
        if jdl_postings:
            return {
                "postings": jdl_postings,
                "provider_used": "jobdatalake",
                "count": len(jdl_postings),
                "errors": errors,
            }
        if jdl_err:
            errors.append(f"JobDataLake failed ({jdl_err}); failing over to JSearch.")
        else:
            errors.append("JobDataLake returned 0 postings; failing over to JSearch.")

    jsearch_postings, jsearch_err = _fetch_jsearch(
        query=query,
        location=location,
        country_code=country_code,
        page=page,
        max_days_old=max_days_old,
    )
    if jsearch_postings:
        return {
            "postings": jsearch_postings,
            "provider_used": "jsearch",
            "count": len(jsearch_postings),
            "errors": errors,
        }

    if jsearch_err:
        errors.append(f"JSearch failed ({jsearch_err}).")
    else:
        errors.append("JSearch returned 0 postings.")

    return {
        "postings": [],
        "provider_used": "none",
        "count": 0,
        "errors": errors,
    }
