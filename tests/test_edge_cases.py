"""Offline stress and failure-mode tests (>200 postings, retries, vague answers, API resilience)."""

from __future__ import annotations

import threading
import uuid
from unittest.mock import MagicMock, patch

import httpx
from langgraph.types import Command

from src.config import MAX_CONCURRENCY
from src.graph.nodes import fetch_postings_node
from src.graph.workflow import compile_scout_graph
from src.schemas import (
    BatchSkillExtraction,
    ClarityAssessment,
    ClarificationResolution,
    IntakeExtraction,
    MarketBrief,
    MarketInsight,
    MarketRecommendations,
    HiringOutlook,
    PostingSkills,
    RunNotes,
)
from src.tools.jobs import search_jobs
from tests.conftest import (
    build_fake_structured_llm,
    build_fake_tool_llm,
    make_default_brief,
    make_posting,
)


def test_250_postings_parallel_send_batching_and_merge() -> None:
    """250 postings fan out across 8 Send batches and aggregate exact DF counts."""
    graph = compile_scout_graph()
    lock = threading.Lock()
    batch_sizes: list[int] = []

    def _batch_handler(pids: list[str]) -> BatchSkillExtraction:
        with lock:
            batch_sizes.append(len(pids))
        return BatchSkillExtraction(
            items=[
                PostingSkills(posting_id=pid, skills=["Python", "Postgres"])
                for pid in pids
            ]
        )

    fake_llm = build_fake_structured_llm(batch_handler=_batch_handler)
    postings_250 = [
        make_posting(
            posting_id=f"job-{i}",
            title=f"Data Analyst {i}",
            company=f"Employer {i % 10}",
            location="Bangalore, IN",
            description="Python and PostgreSQL analytics role.",
        )
        for i in range(250)
    ]

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": postings_250,
            "provider_used": "jobdatalake",
            "count": 250,
            "errors": [],
        }
        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": MAX_CONCURRENCY}
        result = graph.invoke(
            {"raw_request": "Data Analyst, Bangalore", "require_plan_approval": False},
            config=config,
        )

    assert sorted(batch_sizes, reverse=True) == [35, 35, 35, 35, 35, 35, 35, 5]
    assert len(result["batch_skill_extractions"]) == 250
    metrics = result["computed_metrics"]
    assert metrics["total_postings"] == 250
    skill_counts = {row["skill"]: row["count"] for row in metrics["skills"]}
    assert skill_counts["Python"] == 250
    assert skill_counts["PostgreSQL"] == 250


def test_partial_and_failed_batch_llm_falls_back_to_regex() -> None:
    """Batch LLM exception and omitted posting_ids recover deterministically via regex."""
    graph = compile_scout_graph()
    lock = threading.Lock()
    call_idx = {"n": 0}

    def _flaky_batch_handler(pids: list[str]) -> BatchSkillExtraction:
        with lock:
            call_idx["n"] += 1
            current = call_idx["n"]
        if len(pids) == 35:
            raise RuntimeError(f"Simulated LLM batch error on call {current}")
        # Partial omission on second batch: return only first 2 postings
        return BatchSkillExtraction(
            items=[PostingSkills(posting_id=pid, skills=["C++"]) for pid in pids[:2]]
        )

    fake_llm = build_fake_structured_llm(batch_handler=_flaky_batch_handler)
    postings_40 = [
        make_posting(
            posting_id=f"rec-{i}",
            title=f"Platform Engineer {i}",
            company=f"Firm {i % 4}",
            location="Austin, TX",
            description="Requires C++, Node.js, K8s, and PowerBI.",
        )
        for i in range(40)
    ]

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": postings_40,
            "provider_used": "jobdatalake",
            "count": 40,
            "errors": [],
        }
        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": MAX_CONCURRENCY}
        result = graph.invoke(
            {"raw_request": "Platform Engineer, Austin", "require_plan_approval": False},
            config=config,
        )

    assert len(result["batch_skill_extractions"]) == 40
    skill_counts = {row["skill"]: row["count"] for row in result["computed_metrics"]["skills"]}
    assert skill_counts["C++"] == 40
    assert skill_counts["Node.js"] == 38
    assert skill_counts["Kubernetes"] == 38
    assert skill_counts["Power BI"] == 38


def test_zero_postings_caps_broaden_retries_and_enforces_guardrails() -> None:
    """Zero postings stop at MAX_RETRIES=2 and enforce all 0-posting brief guardrails."""
    graph = compile_scout_graph()
    partial_brief = MarketBrief(
        role="Quantum Cobol Architect",
        location="Shimla",
        currency="INR",
        summary="No postings found.",
        insights=[
            MarketInsight(
                dimension="Demand & Volume",
                finding="0 postings found.",
                confidence="High",
                posting_count=99,
                evidence_note="Hallucinated high count.",
            )
        ],
        recommendations=MarketRecommendations(
            suggested_job_title="Quantum Cobol Architect",
            recommended_salary_band="INR 20L - 30L",
            top_skills_to_lead_with=["COBOL", "Qiskit"],
        ),
        hiring_outlook=HiringOutlook(label="Hard to fill", one_line_reason="Thin supply."),
        run_notes=RunNotes(),
    )
    fake_llm = build_fake_structured_llm(
        intake=IntakeExtraction(role="Quantum Cobol Architect", location="Shimla", country_code="in"),
        clarity=ClarityAssessment(
            is_clear=True,
            role="Quantum Cobol Architect",
            location="Shimla",
            country_code="in",
        ),
        brief=partial_brief,
    )

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": [],
            "provider_used": "none",
            "count": 0,
            "errors": ["No results"],
        }
        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": MAX_CONCURRENCY}
        result = graph.invoke(
            {"raw_request": "Quantum Cobol Architect in Shimla", "require_plan_approval": False},
            config=config,
        )

    assert mock_search.invoke.call_count == 3  # initial + 2 broaden retries
    assert result["retry_count"] == 2
    assert len(result["broaden_history"]) == 2
    brief = result["market_brief_json"]
    assert brief["run_notes"]["retries_used"] == 2
    assert brief["run_notes"]["postings_analyzed"] == 0
    assert brief["recommendations"]["top_skills_to_lead_with"] == []
    assert "Undisclosed" in brief["recommendations"]["recommended_salary_band"]
    assert [i["dimension"] for i in brief["insights"]] == [
        "Demand & Volume",
        "Compensation",
        "Skills",
    ]
    assert all(i["confidence"] == "Low" and i["posting_count"] == 0 for i in brief["insights"])


def test_thin_postings_stops_after_one_broaden_retry() -> None:
    """3 initial postings trigger Retry 1, and reaching 20 stops broadening early."""
    graph = compile_scout_graph()
    fake_llm = build_fake_structured_llm()
    calls = {"n": 0}

    def _expanding_search(args: dict) -> dict:
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "postings": [
                    make_posting(posting_id=f"init-{i}", title=f"Data Analyst init {i}")
                    for i in range(3)
                ],
                "provider_used": "jobdatalake",
                "count": 3,
                "errors": [],
            }
        return {
            "postings": [
                make_posting(posting_id=f"retry1-{i}", title=f"Data Analyst broad {i}")
                for i in range(20)
            ],
            "provider_used": "jobdatalake",
            "count": 20,
            "errors": [],
        }

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.side_effect = _expanding_search
        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": MAX_CONCURRENCY}
        result = graph.invoke(
            {"raw_request": "Senior Data Analyst, Bangalore", "require_plan_approval": False},
            config=config,
        )

    assert mock_search.invoke.call_count == 2
    assert result["retry_count"] == 1
    assert len(result["broaden_history"]) == 1
    assert result["market_brief_json"]["run_notes"]["retries_used"] == 1
    assert result["market_brief_json"]["run_notes"]["postings_analyzed"] == 23


def test_vague_clarification_answer_proceeds_without_looping() -> None:
    """Vague clarification replies apply documented assumptions and never re-interrupt."""
    graph = compile_scout_graph()
    fake_llm = build_fake_structured_llm(
        intake=IntakeExtraction(role="Engineer", location="Texas", country_code="us"),
        clarity=ClarityAssessment(
            is_clear=False,
            role="Engineer",
            location="Texas",
            country_code="us",
            ambiguity_reason="Too broad.",
            questions=["Which discipline?", "Which city?"],
        ),
        resolution=ClarificationResolution(
            role="Software Engineer",
            location="Austin, Texas",
            country_code="us",
            assumptions_applied=[
                "Defaulted specialty to Software Engineer",
                "Defaulted Texas target to Austin, TX",
            ],
        ),
        brief=make_default_brief(role="Software Engineer", location="Austin, Texas", currency="USD"),
    )
    postings = [
        make_posting(posting_id=f"v-{i}", title=f"Software Engineer {i}", location="Austin, TX")
        for i in range(16)
    ]

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": postings,
            "provider_used": "jobdatalake",
            "count": 16,
            "errors": [],
        }
        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": MAX_CONCURRENCY}
        graph.invoke({"raw_request": "Engineer, Texas", "require_plan_approval": False}, config=config)
        assert graph.get_state(config).interrupts

        resumed = graph.invoke(Command(resume="any, not sure"), config=config)

    assert not graph.get_state(config).interrupts
    assert "Defaulted specialty to Software Engineer" in resumed["run_notes"]
    assert "Defaulted specialty to Software Engineer" in resumed["market_brief_json"]["run_notes"]["assumptions"]


def test_jobs_api_timeout_failover_dual_429_and_empty_jdl() -> None:
    """search_jobs handles TimeoutException failover, dual 429s, and empty JobDataLake."""
    jsearch_ok = MagicMock(
        status_code=200,
        json=lambda: {
            "status": "OK",
            "data": {
                "jobs": [
                    {
                        "job_id": "js-1",
                        "job_title": "Data Analyst",
                        "employer_name": "Acme Corp",
                        "job_city": "Austin",
                        "job_state": "TX",
                        "job_country": "US",
                        "job_description": "SQL and Python",
                        "job_min_salary": 90000,
                        "job_max_salary": 110000,
                        "job_salary_currency": "USD",
                        "job_salary_period": "YEAR",
                        "job_posted_at_datetime_utc": "2026-12-10T00:00:00Z",
                        "job_apply_link": "https://example.com/1",
                    }
                ]
            },
        },
    )

    # 1. TimeoutException on all 3 JobDataLake attempts -> JSearch failover
    client_timeout = MagicMock()
    client_timeout.__enter__.return_value = client_timeout
    client_timeout.get.side_effect = [
        httpx.TimeoutException("t1"),
        httpx.TimeoutException("t2"),
        httpx.TimeoutException("t3"),
        jsearch_ok,
    ]
    with (
        patch("src.tools.jobs.get_jobdatalake_api_key", return_value="test-jdl"),
        patch("src.tools.jobs.get_rapidapi_key", return_value="test-rapid"),
        patch("src.tools.jobs.httpx.Client", return_value=client_timeout),
        patch("src.tools.jobs.time.sleep") as sleep_mock_1,
    ):
        res_timeout = search_jobs.invoke({"query": "Data Analyst", "location": "Austin", "country_code": "us"})

    assert res_timeout["provider_used"] == "jsearch"
    assert res_timeout["count"] == 1
    assert [c.args[0] for c in sleep_mock_1.call_args_list] == [1.5, 3.0]
    assert "TimeoutException" in res_timeout["errors"][0]

    # 2. Both providers return HTTP 429 -> clean none response without raising
    client_429 = MagicMock()
    client_429.__enter__.return_value = client_429
    client_429.get.return_value = MagicMock(status_code=429, text="rate limited")
    with (
        patch("src.tools.jobs.get_jobdatalake_api_key", return_value="test-jdl"),
        patch("src.tools.jobs.get_rapidapi_key", return_value="test-rapid"),
        patch("src.tools.jobs.httpx.Client", return_value=client_429),
        patch("src.tools.jobs.time.sleep") as sleep_mock_2,
    ):
        res_429 = search_jobs.invoke({"query": "Data Analyst", "location": "Austin", "country_code": "us"})

    assert res_429["postings"] == []
    assert res_429["provider_used"] == "none"
    assert res_429["count"] == 0
    assert len(res_429["errors"]) == 2
    assert [c.args[0] for c in sleep_mock_2.call_args_list] == [1.5, 3.0, 1.5, 3.0]

    # 3. JobDataLake returns 0 postings -> automatic JSearch failover
    jdl_empty = MagicMock(status_code=200, json=lambda: {"found": 0, "jobs": []})
    client_empty = MagicMock()
    client_empty.__enter__.return_value = client_empty
    client_empty.get.side_effect = [jdl_empty, jsearch_ok]
    with (
        patch("src.tools.jobs.get_jobdatalake_api_key", return_value="test-jdl"),
        patch("src.tools.jobs.get_rapidapi_key", return_value="test-rapid"),
        patch("src.tools.jobs.httpx.Client", return_value=client_empty),
    ):
        res_empty = search_jobs.invoke({"query": "Data Analyst", "location": "Austin", "country_code": "us"})

    assert res_empty["provider_used"] == "jsearch"
    assert res_empty["count"] == 1
    assert any("0 postings" in err for err in res_empty["errors"])


def test_fetch_postings_deterministic_fallback_on_empty_tool_calls() -> None:
    """fetch_postings_node invokes search_jobs deterministically when LLM emits no tool calls."""
    with (
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": [make_posting(posting_id="fb-1", title="Data Analyst")],
            "provider_used": "jobdatalake",
            "count": 1,
            "errors": [],
        }
        out = fetch_postings_node(
            {
                "role": "Data Analyst",
                "country_code": "in",
                "search_plan": {
                    "title_variants": ["Data Analyst"],
                    "location_query": "Bangalore",
                    "country_code": "in",
                    "max_days_old": 30,
                    "target_postings": 40,
                },
                "retry_count": 0,
                "raw_postings": [],
                "api_errors": [],
                "run_notes": [],
            }
        )

    assert len(out["raw_postings"]) == 1
    assert mock_search.invoke.call_args[0][0]["per_page"] == 40
    assert any("Deterministic search_jobs fallback invoked" in note for note in out["run_notes"])
