"""Offline unit tests for salary annualization, FX conversion, and quantiles."""

from __future__ import annotations

import pytest

from src.analysis.metrics import compute_confidence_tags
from src.analysis.salary import annualize_salary, compute_salary_metrics, convert_currency
from tests.conftest import make_posting


def test_hourly_explicit_and_implicit_annualization() -> None:
    """Explicit hourly and implicit <300 USD rates both annualize at 2,080 hrs/yr."""
    explicit_annual, note_explicit = annualize_salary(50.0, "hour", "USD")
    assert explicit_annual == pytest.approx(104000.0)
    assert note_explicit is not None and "2,080" in note_explicit

    implicit_annual, note_implicit = annualize_salary(45.0, None, "USD")
    assert implicit_annual == pytest.approx(93600.0)
    assert note_implicit == note_explicit


def test_monthly_explicit_and_implicit_annualization() -> None:
    """Explicit monthly and implicit INR/non-INR monthly rates annualize at 12x."""
    inr_explicit, note_inr = annualize_salary(80000.0, "month", "INR")
    assert inr_explicit == pytest.approx(960000.0)
    assert note_inr is not None and "12x" in note_inr

    inr_implicit, note_inr_imp = annualize_salary(80000.0, None, "INR")
    assert inr_implicit == pytest.approx(960000.0)
    assert note_inr_imp == note_inr

    usd_monthly_imp, note_usd_imp = annualize_salary(5000.0, None, "USD")
    assert usd_monthly_imp == pytest.approx(60000.0)
    assert note_usd_imp == note_inr


def test_mixed_currency_inr_pivot_fx_and_quantiles() -> None:
    """Mixed USD, INR, GBP, and EUR salaries normalize cleanly via INR pivot."""
    postings = [
        # 100,000 USD -> 100,000 USD
        make_posting(
            posting_id="s1",
            salary_min=100000.0,
            salary_max=100000.0,
            salary_currency="USD",
            salary_period="year",
        ),
        # 8,400,000 INR -> 8,400,000 / 84 = 100,000 USD
        make_posting(
            posting_id="s2",
            salary_min=8400000.0,
            salary_max=8400000.0,
            salary_currency="INR",
            salary_period="year",
        ),
        # 84,000 GBP -> 84,000 * 107 / 84 = 107,000 USD
        make_posting(
            posting_id="s3",
            salary_min=84000.0,
            salary_max=84000.0,
            salary_currency="GBP",
            salary_period="year",
        ),
        # 84,000 EUR -> 84,000 * 91 / 84 = 91,000 USD
        make_posting(
            posting_id="s4",
            salary_min=84000.0,
            salary_max=84000.0,
            salary_currency="EUR",
            salary_period="year",
        ),
        # Undisclosed posting
        make_posting(posting_id="s5"),
    ]

    metrics = compute_salary_metrics(postings, target_currency="USD", default_country_code="us")
    assert metrics["currency"] == "USD"
    assert metrics["total_postings"] == 5
    assert metrics["disclosed_count"] == 4
    assert metrics["disclosure_pct"] == pytest.approx(80.0)
    # Sorted USD values: [91000, 100000, 100000, 107000]
    assert metrics["p25"] == 97750
    assert metrics["median"] == 100000
    assert metrics["p75"] == 101750
    assert metrics["min_salary"] == pytest.approx(91000.0)
    assert metrics["max_salary"] == pytest.approx(107000.0)
    assert "Static FX rates used via INR pivot" in metrics["assumptions"]


def test_small_sample_quantile_safety_n1_and_n2() -> None:
    """Linear-interpolation percentiles handle N=1 and N=2 without StatisticsError."""
    n1 = compute_salary_metrics(
        [
            make_posting(
                posting_id="n1",
                salary_min=120000.0,
                salary_max=120000.0,
                salary_currency="USD",
                salary_period="year",
            )
        ],
        target_currency="USD",
    )
    assert n1["p25"] == 120000
    assert n1["median"] == 120000
    assert n1["p75"] == 120000

    n2 = compute_salary_metrics(
        [
            make_posting(
                posting_id="n2a",
                salary_min=100000.0,
                salary_max=100000.0,
                salary_currency="USD",
                salary_period="year",
            ),
            make_posting(
                posting_id="n2b",
                salary_min=200000.0,
                salary_max=200000.0,
                salary_currency="USD",
                salary_period="year",
            ),
        ],
        target_currency="USD",
    )
    assert n2["p25"] == 125000
    assert n2["median"] == 150000
    assert n2["p75"] == 175000


def test_zero_disclosure_and_empty_postings_safe() -> None:
    """Zero disclosed salaries and empty lists avoid division/quantile errors."""
    none_postings = [make_posting(posting_id=f"z{i}") for i in range(4)]
    metrics_none = compute_salary_metrics(none_postings, target_currency="INR")
    assert metrics_none["disclosed_count"] == 0
    assert metrics_none["disclosure_pct"] == pytest.approx(0.0)
    assert metrics_none["median"] is None
    assert metrics_none["p25"] is None
    assert metrics_none["p75"] is None
    assert "No salary data disclosed in fetched postings" in metrics_none["assumptions"]

    conf = compute_confidence_tags(
        total_postings=len(none_postings),
        disclosure_pct=metrics_none["disclosure_pct"],
        top_skills_count=5,
    )
    assert conf["compensation"] == "Low"

    metrics_empty = compute_salary_metrics([], target_currency="USD")
    assert metrics_empty["total_postings"] == 0
    assert metrics_empty["disclosed_count"] == 0
    assert metrics_empty["disclosure_pct"] == pytest.approx(0.0)
    assert metrics_empty["median"] is None


def test_unknown_currency_fallback_does_not_crash() -> None:
    """Unknown currency keeps unconverted figure safely and logs fallback assumption."""
    assert convert_currency(5000000.0, "JPY", "USD") == pytest.approx(5000000.0)

    metrics = compute_salary_metrics(
        [
            make_posting(
                posting_id="jpy1",
                salary_min=5000000.0,
                salary_max=5000000.0,
                salary_currency="JPY",
                salary_period="year",
            )
        ],
        target_currency="USD",
    )
    assert metrics["disclosed_count"] == 1
    assert metrics["median"] == 5000000
    assert any("JPY" in note and "fallback" in note for note in metrics["assumptions"])
