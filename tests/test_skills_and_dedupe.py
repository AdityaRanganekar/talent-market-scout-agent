"""Offline unit tests for skill canonicalization, DF counting, regex, and dedupe."""

from __future__ import annotations

import pytest

from src.analysis.dedupe import deduplicate_postings
from src.analysis.skills import (
    aggregate_skill_frequencies,
    canonicalize_skill,
    extract_skills_regex,
)
from tests.conftest import make_posting


def test_skill_variant_merging() -> None:
    """Common aliases normalize consistently to curated canonical names."""
    assert canonicalize_skill("Postgres") == "PostgreSQL"
    assert canonicalize_skill("postgresql") == "PostgreSQL"
    assert canonicalize_skill("psql") == "PostgreSQL"
    assert canonicalize_skill("k8s") == "Kubernetes"
    assert canonicalize_skill("PowerBI") == "Power BI"
    assert canonicalize_skill("Amazon Web Services") == "AWS"


def test_document_frequency_counts_once_per_posting() -> None:
    """Repeated skill variants within a single posting count once toward DF."""
    batches = [
        {"posting_id": "p1", "skills": ["Postgres", "postgresql", "psql", "Python"]},
        {"posting_id": "p2", "skills": ["PostgreSQL", "k8s"]},
    ]
    freq = aggregate_skill_frequencies(batches, total_postings=2)
    by_skill = {row["skill"]: row for row in freq}

    assert by_skill["PostgreSQL"]["count"] == 2
    assert by_skill["PostgreSQL"]["pct_of_postings"] == pytest.approx(100.0)
    assert by_skill["Kubernetes"]["count"] == 1
    assert by_skill["Kubernetes"]["pct_of_postings"] == pytest.approx(50.0)
    assert by_skill["Python"]["count"] == 1
    assert by_skill["Python"]["pct_of_postings"] == pytest.approx(50.0)


def test_regex_boundary_precision_and_false_positive_regressions() -> None:
    """Regex fallback handles symbol tokens while avoiding prose and .js collisions."""
    symbols_text = "Seeking engineer with C++, C#, .NET, CI/CD, Node.js, K8s, and PowerBI."
    extracted = extract_skills_regex(symbols_text)
    assert set(extracted) == {
        "C++",
        "C#",
        ".NET",
        "CI/CD",
        "Node.js",
        "Kubernetes",
        "Power BI",
    }
    assert "JavaScript" not in extracted

    prose_only = "We plan to go to the next rest stop in spring."
    assert extract_skills_regex(prose_only) == []


def test_two_stage_deduplication_preserves_order_and_drops_empty() -> None:
    """Deduplication drops empty rows, same-provider IDs, and cross-provider hashes."""
    postings = [
        make_posting(
            posting_id="1",
            source="jobdatalake",
            title="Data Analyst",
            company="Acme Corp",
            location="Austin, TX",
        ),
        # Empty title + description -> dropped
        make_posting(posting_id="empty", title="", description=""),
        # Same-provider duplicate ID -> dropped
        make_posting(
            posting_id="1",
            source="jobdatalake",
            title="Data Analyst",
            company="Acme Corp",
            location="Austin, TX",
        ),
        # Cross-provider duplicate (different ID & punctuation) -> dropped
        make_posting(
            posting_id="js-999",
            source="jsearch",
            title="Data Analyst!",
            company="Acme Corp.",
            location="Austin TX",
        ),
        # Second unique posting -> kept in original relative order
        make_posting(
            posting_id="2",
            source="jsearch",
            title="Senior Data Analyst",
            company="Beta Inc",
            location="Dallas, TX",
        ),
    ]

    unique, removed = deduplicate_postings(postings)
    assert len(unique) == 2
    assert removed == 3
    assert [p["id"] for p in unique] == ["1", "2"]
