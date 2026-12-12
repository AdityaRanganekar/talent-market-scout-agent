"""Deterministic talent market metrics and confidence scoring."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any, Optional

from src.analysis.salary import compute_salary_metrics
from src.analysis.skills import aggregate_skill_frequencies
from src.config import (
    HIGH_CONFIDENCE_POSTINGS,
    HIGH_SALARY_DISCLOSURE_PCT,
    MEDIUM_CONFIDENCE_POSTINGS,
    MEDIUM_SALARY_DISCLOSURE_PCT,
)


def _parse_created_utc(raw_created: Any) -> Optional[datetime]:
    """Parse ISO-8601 date/timestamp strings into timezone-aware UTC datetimes."""
    if not isinstance(raw_created, str) or not raw_created.strip():
        return None
    text = raw_created.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _compute_recency_buckets(
    postings: list[dict[str, Any]],
    ref_now: datetime,
) -> dict[str, Any]:
    """Bucket postings into mutually exclusive age windows plus freshness percentages."""
    buckets = {
        "0-7d": 0,
        "8-14d": 0,
        "15-30d": 0,
        "older_or_unknown": 0,
    }
    for posting in postings:
        created_dt = _parse_created_utc(posting.get("created"))
        if created_dt is None:
            buckets["older_or_unknown"] += 1
            continue
        age_days = (ref_now - created_dt).total_seconds() / 86400.0
        if age_days <= 7.0:
            buckets["0-7d"] += 1
        elif age_days <= 14.0:
            buckets["8-14d"] += 1
        elif age_days <= 30.0:
            buckets["15-30d"] += 1
        else:
            buckets["older_or_unknown"] += 1

    total = len(postings)
    within_7 = buckets["0-7d"]
    within_30 = buckets["0-7d"] + buckets["8-14d"] + buckets["15-30d"]
    return {
        **buckets,
        "within_7_days_pct": round((within_7 / total) * 100.0, 1) if total > 0 else 0.0,
        "within_30_days_pct": round((within_30 / total) * 100.0, 1) if total > 0 else 0.0,
    }


def _compute_top_employers(
    postings: list[dict[str, Any]],
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Return top hiring employers sorted by posting count descending, then name."""
    counts: Counter[str] = Counter()
    for posting in postings:
        company = str(posting.get("company") or "").strip()
        if company and company.lower() != "unknown":
            counts[company] += 1

    ordered = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]
    return [{"company": company, "count": count} for company, count in ordered]


def compute_confidence_tags(
    total_postings: int,
    disclosure_pct: float,
    top_skills_count: int,
) -> dict[str, str]:
    """Compute deterministic High/Medium/Low confidence tags per analytical pillar."""
    if total_postings >= HIGH_CONFIDENCE_POSTINGS:
        demand_conf = "High"
    elif total_postings >= MEDIUM_CONFIDENCE_POSTINGS:
        demand_conf = "Medium"
    else:
        demand_conf = "Low"

    if (
        total_postings >= HIGH_CONFIDENCE_POSTINGS
        and disclosure_pct >= HIGH_SALARY_DISCLOSURE_PCT
    ):
        comp_conf = "High"
    elif (
        total_postings >= MEDIUM_CONFIDENCE_POSTINGS
        and disclosure_pct >= MEDIUM_SALARY_DISCLOSURE_PCT
    ):
        comp_conf = "Medium"
    else:
        comp_conf = "Low"

    if total_postings >= HIGH_CONFIDENCE_POSTINGS and top_skills_count >= 3:
        skills_conf = "High"
    elif total_postings >= MEDIUM_CONFIDENCE_POSTINGS and top_skills_count >= 1:
        skills_conf = "Medium"
    else:
        skills_conf = "Low"

    return {
        "demand": demand_conf,
        "compensation": comp_conf,
        "skills": skills_conf,
    }


def compute_all_metrics(
    postings: list[dict[str, Any]],
    batch_extractions: list[dict[str, Any]],
    target_currency: str,
    country_code: str = "us",
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Compute the complete deterministic analytics payload for downstream synthesis."""
    if now is None:
        ref_now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        ref_now = now.replace(tzinfo=timezone.utc)
    else:
        ref_now = now.astimezone(timezone.utc)

    total_postings = len(postings)
    providers_used = sorted(
        {
            str(p.get("source")).strip()
            for p in postings
            if p.get("source") and str(p.get("source")).strip()
        }
    )
    recency = _compute_recency_buckets(postings, ref_now=ref_now)
    top_employers = _compute_top_employers(postings)
    compensation = compute_salary_metrics(
        postings,
        target_currency=target_currency,
        default_country_code=country_code,
    )
    skills = aggregate_skill_frequencies(
        batch_extractions,
        total_postings=total_postings,
    )
    confidence = compute_confidence_tags(
        total_postings=total_postings,
        disclosure_pct=float(compensation["disclosure_pct"]),
        top_skills_count=len(skills),
    )

    return {
        "total_postings": total_postings,
        "providers_used": providers_used,
        "demand": {
            "total_postings": total_postings,
            "providers_used": providers_used,
            "recency": recency,
            "top_employers": top_employers,
        },
        "compensation": compensation,
        "skills": skills,
        "confidence": confidence,
    }
