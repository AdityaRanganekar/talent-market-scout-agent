"""Shared offline fixtures and deterministic fake LLM helpers for pytest."""

from __future__ import annotations

import re
from typing import Any, Callable, Optional
from unittest.mock import MagicMock

import pytest

from src.schemas import (
    BatchSkillExtraction,
    ClarityAssessment,
    ClarificationResolution,
    HiringOutlook,
    IntakeExtraction,
    MarketBrief,
    MarketInsight,
    MarketRecommendations,
    PostingSkills,
    RunNotes,
    SearchPlan,
)


@pytest.fixture(autouse=True)
def _force_offline_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear API key environment variables so tests prove 100% offline determinism."""
    for key in ("GOOGLE_API_KEY", "JOBDATALAKE_API_KEY", "RAPIDAPI_KEY"):
        monkeypatch.delenv(key, raising=False)


def make_posting(
    *,
    posting_id: str = "p1",
    source: str = "jobdatalake",
    title: str = "Data Analyst",
    company: str = "Acme Corp",
    location: str = "Bangalore, IN",
    description: str = "Python, SQL, Power BI",
    salary_min: Optional[float] = None,
    salary_max: Optional[float] = None,
    salary_currency: Optional[str] = None,
    salary_period: Optional[str] = None,
    created: Optional[str] = "2026-12-10T00:00:00Z",
    url: Optional[str] = "https://example.com/job/1",
) -> dict[str, Any]:
    """Build a normalized 12-field posting dictionary matching src/tools/jobs.py."""
    return {
        "id": posting_id,
        "source": source,
        "title": title,
        "company": company,
        "location": location,
        "description": description,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": salary_currency,
        "salary_period": salary_period,
        "created": created,
        "url": url,
    }


def make_default_brief(
    *,
    role: str = "Data Analyst",
    location: str = "Bangalore",
    currency: str = "INR",
) -> MarketBrief:
    """Create a valid baseline MarketBrief instance for mocked graph tests."""
    return MarketBrief(
        role=role,
        location=location,
        currency=currency,
        summary=f"Market overview for {role} in {location}.",
        insights=[
            MarketInsight(
                dimension="Demand & Volume",
                finding="Active market demand observed.",
                confidence="Medium",
                posting_count=20,
                evidence_note="Deterministic sample count.",
            ),
            MarketInsight(
                dimension="Compensation",
                finding="Sample compensation statistics.",
                confidence="Low",
                posting_count=0,
                evidence_note="Disclosure tracking.",
            ),
            MarketInsight(
                dimension="Skills",
                finding="Core technical skills identified.",
                confidence="Medium",
                posting_count=20,
                evidence_note="Per-posting document frequency.",
            ),
        ],
        recommendations=MarketRecommendations(
            suggested_job_title=role,
            recommended_salary_band="INR 12L - 18L",
            top_skills_to_lead_with=["Python", "SQL"],
        ),
        hiring_outlook=HiringOutlook(
            label="Competitive",
            one_line_reason="Steady demand with focused technical requirements.",
        ),
        run_notes=RunNotes(),
    )


def extract_ids_from_batch_prompt(messages: Any) -> list[str]:
    """Parse posting_id values from analyze_batch_node's HumanMessage prompt."""
    if not isinstance(messages, list) or len(messages) < 2:
        return []
    content = str(getattr(messages[1], "content", ""))
    return re.findall(r"posting_id:\s*([^\s|]+)", content)


def build_fake_structured_llm(
    *,
    intake: Optional[IntakeExtraction] = None,
    clarity: Optional[ClarityAssessment] = None,
    resolution: Optional[ClarificationResolution] = None,
    search_plan: Optional[SearchPlan] = None,
    brief: Optional[MarketBrief] = None,
    batch_handler: Optional[Callable[[list[str]], BatchSkillExtraction]] = None,
) -> Callable[[type[Any], float], Any]:
    """Return a mock factory replacing src.graph.nodes.get_structured_llm."""
    default_intake = intake or IntakeExtraction(
        role="Data Analyst",
        location="Bangalore",
        country_code="in",
    )
    default_clarity = clarity or ClarityAssessment(
        is_clear=True,
        role=default_intake.role,
        location=default_intake.location,
        country_code=default_intake.country_code,
    )
    default_resolution = resolution or ClarificationResolution(
        role="Software Engineer",
        location="Austin, Texas",
        country_code="us",
        assumptions_applied=[],
    )
    default_plan = search_plan or SearchPlan(
        title_variants=[default_clarity.role],
        location_query=default_clarity.location,
        country_code=default_clarity.country_code,
        max_days_old=30,
        target_postings=60,
    )
    default_brief = brief or make_default_brief(
        role=default_clarity.role,
        location=default_clarity.location,
        currency="INR" if default_clarity.country_code == "in" else "USD",
    )

    def _factory(schema: type[Any], temperature: float = 0.0) -> MagicMock:
        mock = MagicMock()
        if schema is IntakeExtraction:
            mock.invoke.return_value = default_intake
        elif schema is ClarityAssessment:
            mock.invoke.return_value = default_clarity
        elif schema is ClarificationResolution:
            mock.invoke.return_value = default_resolution
        elif schema is SearchPlan:
            mock.invoke.return_value = default_plan
        elif schema is BatchSkillExtraction:

            def _invoke_batch(messages: Any) -> BatchSkillExtraction:
                pids = extract_ids_from_batch_prompt(messages)
                if batch_handler is not None:
                    return batch_handler(pids)
                return BatchSkillExtraction(
                    items=[
                        PostingSkills(posting_id=pid, skills=["Python", "SQL"])
                        for pid in pids
                    ]
                )

            mock.invoke.side_effect = _invoke_batch
        elif schema is MarketBrief:
            mock.invoke.return_value = default_brief.model_copy(deep=True)
        else:
            raise AssertionError(f"Unexpected schema requested in test: {schema}")
        return mock

    return _factory


def build_fake_tool_llm(
    tool_calls_factory: Optional[Callable[[Any], list[dict[str, Any]]]] = None,
) -> Callable[[list[Any], float], Any]:
    """Return a mock factory replacing src.graph.nodes.get_tool_bound_llm."""

    def _factory(tools: list[Any], temperature: float = 0.0) -> MagicMock:
        mock = MagicMock()

        def _invoke(messages: Any) -> MagicMock:
            calls = tool_calls_factory(messages) if tool_calls_factory else []
            return MagicMock(tool_calls=calls)

        mock.invoke.side_effect = _invoke
        return mock

    return _factory
