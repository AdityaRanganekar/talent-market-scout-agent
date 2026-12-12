"""Deterministic salary annualization, FX conversion, and percentile analytics."""

from __future__ import annotations

import math
from typing import Any, Optional

from src.config import COUNTRY_CURRENCY_MAP, STATIC_FX_TO_INR

_HOURLY_INFERENCE_CURRENCIES: frozenset[str] = frozenset({"USD", "GBP", "EUR", "CAD", "AUD"})


def _to_positive_float(value: Any) -> Optional[float]:
    """Coerce numeric salary bounds to positive floats, returning None otherwise."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _convert_currency_with_note(
    amount: float,
    from_currency: str,
    to_currency: str,
) -> tuple[float, Optional[str]]:
    """Convert salary amount via the INR pivot table and return any fallback note."""
    src = (from_currency or "").strip().upper()
    dst = (to_currency or "").strip().upper()

    if not src or not dst:
        return float(amount), "Missing currency code; kept unconverted salary value as fallback"
    if src == dst:
        return float(amount), None

    src_rate = STATIC_FX_TO_INR.get(src)
    dst_rate = STATIC_FX_TO_INR.get(dst)
    if src_rate is None or dst_rate is None:
        unknown = src if src_rate is None else dst
        return (
            float(amount),
            f"Unknown currency '{unknown}' outside static FX table; kept unconverted value as fallback",
        )

    converted = float(amount) * src_rate / dst_rate
    return converted, "Static FX rates used via INR pivot"


def convert_currency(amount: float, from_currency: str, to_currency: str) -> float:
    """Convert an amount from ``from_currency`` to ``to_currency`` using INR FX pivot."""
    converted, _ = _convert_currency_with_note(amount, from_currency, to_currency)
    return converted


def annualize_salary(
    amount: float,
    period: Optional[str],
    currency: str,
) -> tuple[float, Optional[str]]:
    """Normalize hourly, monthly, or annual compensation into an annual figure."""
    period_norm = period.strip().lower() if isinstance(period, str) and period.strip() else None
    curr = (currency or "USD").strip().upper()

    if period_norm == "hour" or (
        period_norm is None and curr in _HOURLY_INFERENCE_CURRENCIES and amount < 300
    ):
        return float(amount) * 2080.0, "Hourly rates annualized at 2,080 hrs/yr"

    if period_norm == "month" or (
        period_norm is None
        and ((curr == "INR" and amount < 250000) or (curr != "INR" and 300 <= amount < 20000))
    ):
        return float(amount) * 12.0, "Monthly rates annualized at 12x"

    return float(amount), None


def _percentile(sorted_vals: list[float], p: float) -> float:
    """Compute linear-interpolation percentile on a non-empty sorted list."""
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = (p / 100.0) * (len(sorted_vals) - 1)
    lower = int(math.floor(idx))
    upper = int(math.ceil(idx))
    fraction = idx - lower
    return sorted_vals[lower] + fraction * (sorted_vals[upper] - sorted_vals[lower])


def _append_unique(notes: list[str], note: Optional[str]) -> None:
    """Append a non-empty assumption note once while preserving order."""
    if note and note not in notes:
        notes.append(note)


def compute_salary_metrics(
    postings: list[dict[str, Any]],
    target_currency: str,
    default_country_code: str = "us",
) -> dict[str, Any]:
    """Compute deterministic annual salary disclosure, median, P25-P75, and bounds."""
    resolved_target = (target_currency or "USD").strip().upper()
    fallback_src_currency = COUNTRY_CURRENCY_MAP.get(
        (default_country_code or "us").strip().lower(), "USD"
    )
    total_postings = len(postings)
    annualized_values: list[float] = []
    assumptions: list[str] = []

    for posting in postings:
        s_min = _to_positive_float(posting.get("salary_min"))
        s_max = _to_positive_float(posting.get("salary_max"))
        if s_min is None and s_max is None:
            continue

        if s_min is not None and s_max is not None:
            midpoint = (s_min + s_max) / 2.0
        else:
            midpoint = s_min if s_min is not None else float(s_max)

        raw_curr = posting.get("salary_currency")
        src_currency = (
            str(raw_curr).strip().upper()
            if isinstance(raw_curr, str) and raw_curr.strip()
            else fallback_src_currency
        )
        if not (isinstance(raw_curr, str) and raw_curr.strip()):
            _append_unique(
                assumptions,
                f"Undisclosed salary currency defaulted to {fallback_src_currency} from country '{default_country_code.lower()}'",
            )

        annual_src, annual_note = annualize_salary(
            midpoint,
            posting.get("salary_period"),
            src_currency,
        )
        _append_unique(assumptions, annual_note)

        converted, fx_note = _convert_currency_with_note(
            annual_src, src_currency, resolved_target
        )
        _append_unique(assumptions, fx_note)
        annualized_values.append(converted)

    disclosed_count = len(annualized_values)
    disclosure_pct = (
        round((disclosed_count / total_postings) * 100.0, 1) if total_postings > 0 else 0.0
    )

    if disclosed_count == 0:
        _append_unique(assumptions, "No salary data disclosed in fetched postings")
        return {
            "currency": resolved_target,
            "total_postings": total_postings,
            "disclosed_count": 0,
            "disclosure_pct": disclosure_pct,
            "median": None,
            "p25": None,
            "p75": None,
            "min_salary": None,
            "max_salary": None,
            "assumptions": assumptions,
        }

    sorted_vals = sorted(annualized_values)
    return {
        "currency": resolved_target,
        "total_postings": total_postings,
        "disclosed_count": disclosed_count,
        "disclosure_pct": disclosure_pct,
        "median": round(_percentile(sorted_vals, 50.0)),
        "p25": round(_percentile(sorted_vals, 25.0)),
        "p75": round(_percentile(sorted_vals, 75.0)),
        "min_salary": round(sorted_vals[0], 2),
        "max_salary": round(sorted_vals[-1], 2),
        "assumptions": assumptions,
    }
