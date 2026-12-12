"""Offline FastAPI TestClient suite covering endpoints, CORS, HITL, and error codes."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import src.api.app as api_app
from src.config import FALLBACK_LLM_MODEL, PRIMARY_LLM_MODEL
from src.graph.workflow import compile_scout_graph
from src.schemas import (
    ClarityAssessment,
    ClarificationResolution,
    IntakeExtraction,
    SearchPlan,
)
from tests.conftest import (
    build_fake_structured_llm,
    build_fake_tool_llm,
    make_default_brief,
    make_posting,
)


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Provide a FastAPI TestClient backed by an isolated compiled graph instance."""
    monkeypatch.setattr(api_app, "scout_graph", compile_scout_graph())
    return TestClient(api_app.app)


def test_health_and_root_endpoints(client: TestClient) -> None:
    """Both GET / and GET /health return 200 OK with configured model metadata."""
    for path in ("/", "/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["service"] == "talent-market-scout-agent"
        assert body["primary_model"] == PRIMARY_LLM_MODEL
        assert body["fallback_model"] == FALLBACK_LLM_MODEL


@pytest.mark.parametrize(
    "origin",
    ["http://localhost:5173", "https://talent-scout-demo.vercel.app"],
)
def test_cors_preflight_allows_local_and_vercel_origins(
    client: TestClient,
    origin: str,
) -> None:
    """CORS middleware permits localhost dev servers and *.vercel.app preview URLs."""
    resp = client.options(
        "/api/scout/start",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == origin


def test_start_clear_request_completes_immediately(client: TestClient) -> None:
    """Clear request completes in one /api/scout/start call with brief and metrics."""
    fake_llm = build_fake_structured_llm(
        intake=IntakeExtraction(role="Data Analyst", location="Bangalore", country_code="in"),
        clarity=ClarityAssessment(
            is_clear=True,
            role="Data Analyst",
            location="Bangalore",
            country_code="in",
        ),
        brief=make_default_brief(role="Data Analyst", location="Bangalore", currency="INR"),
    )
    postings = [
        make_posting(posting_id=f"api-{i}", title=f"Data Analyst {i}", location="Bangalore, IN")
        for i in range(18)
    ]

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": postings,
            "provider_used": "jobdatalake",
            "count": 18,
            "errors": [],
        }
        resp = client.post(
            "/api/scout/start",
            json={"raw_request": "Data Analyst, Bangalore", "require_plan_approval": False},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "completed"
    assert data["thread_id"]
    assert data["market_brief_json"]["run_notes"]["postings_analyzed"] == 18
    assert "# Talent Market Brief: Data Analyst — Bangalore" in data["market_brief_md"]
    assert data["computed_metrics"]["total_postings"] == 18


def test_multi_pause_rest_lifecycle_start_and_two_resumes(client: TestClient) -> None:
    """Ambiguous request with plan approval pauses twice and completes on same thread_id."""
    questions = ["Which engineering specialty?", "Which Texas metro area?"]
    fake_llm = build_fake_structured_llm(
        intake=IntakeExtraction(role="Engineer", location="Texas", country_code="us"),
        clarity=ClarityAssessment(
            is_clear=False,
            role="Engineer",
            location="Texas",
            country_code="us",
            ambiguity_reason="Role and state are too broad.",
            questions=questions,
        ),
        resolution=ClarificationResolution(
            role="Software Engineer",
            location="Austin, Texas",
            country_code="us",
        ),
        search_plan=SearchPlan(
            title_variants=["Software Engineer"],
            location_query="Austin, Texas",
            country_code="us",
            max_days_old=30,
            target_postings=60,
        ),
        brief=make_default_brief(role="Software Engineer", location="Austin, Texas", currency="USD"),
    )
    postings = [
        make_posting(posting_id=f"tx-{i}", title=f"Software Engineer {i}", location="Austin, TX")
        for i in range(20)
    ]

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": postings,
            "provider_used": "jobdatalake",
            "count": 20,
            "errors": [],
        }

        # Step 1: start -> Pause #1 (clarification)
        r_start = client.post(
            "/api/scout/start",
            json={"raw_request": "Engineer, Texas", "require_plan_approval": True},
        )
        assert r_start.status_code == 200
        d1 = r_start.json()
        assert d1["status"] == "interrupted"
        assert d1["interrupt_payload"]["pause_type"] == "clarification"
        assert d1["interrupt_payload"]["questions"] == questions
        thread_id = d1["thread_id"]

        # Step 2: resume Pause #1 -> Pause #2 (plan_approval)
        r_res1 = client.post(
            "/api/scout/resume",
            json={
                "thread_id": thread_id,
                "resume_value": "Software Engineer in Austin, Texas",
            },
        )
        assert r_res1.status_code == 200
        d2 = r_res1.json()
        assert d2["thread_id"] == thread_id
        assert d2["status"] == "interrupted"
        assert d2["interrupt_payload"]["pause_type"] == "plan_approval"
        assert d2["interrupt_payload"]["search_plan"]["location_query"] == "Austin, Texas"

        # Step 3: resume Pause #2 -> completed
        r_res2 = client.post(
            "/api/scout/resume",
            json={"thread_id": thread_id, "resume_value": {"approved": True}},
        )
        assert r_res2.status_code == 200
        d3 = r_res2.json()
        assert d3["thread_id"] == thread_id
        assert d3["status"] == "completed"
        assert d3["market_brief_json"]["role"] == "Software Engineer"
        assert d3["market_brief_json"]["run_notes"]["questions_asked"] == questions
        assert (
            d3["market_brief_json"]["run_notes"]["answers_given"]
            == "Software Engineer in Austin, Texas"
        )


def test_resume_error_paths_404_409_and_422(client: TestClient) -> None:
    """Resume returns 404 on unknown thread, 409 on completed thread, and 422 on invalid edits."""
    # 404: unknown thread_id
    r_404 = client.post(
        "/api/scout/resume",
        json={"thread_id": "non-existent-thread-123", "resume_value": "hello"},
    )
    assert r_404.status_code == 404

    fake_llm = build_fake_structured_llm(
        intake=IntakeExtraction(role="Data Analyst", location="Bangalore", country_code="in"),
        clarity=ClarityAssessment(
            is_clear=True,
            role="Data Analyst",
            location="Bangalore",
            country_code="in",
        ),
        search_plan=SearchPlan(
            title_variants=["Data Analyst"],
            location_query="Bangalore",
            country_code="in",
            max_days_old=30,
            target_postings=60,
        ),
        brief=make_default_brief(role="Data Analyst", location="Bangalore", currency="INR"),
    )
    postings = [
        make_posting(posting_id=f"e-{i}", title=f"Data Analyst {i}", location="Bangalore, IN")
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

        # 409: already completed thread
        r_done = client.post(
            "/api/scout/start",
            json={"raw_request": "Data Analyst, Bangalore", "require_plan_approval": False},
        )
        assert r_done.status_code == 200
        done_tid = r_done.json()["thread_id"]
        r_409 = client.post(
            "/api/scout/resume",
            json={"thread_id": done_tid, "resume_value": "extra"},
        )
        assert r_409.status_code == 409

        # 422: Pause #2 invalid SearchPlan edit (title_variants=[])
        r_p2 = client.post(
            "/api/scout/start",
            json={"raw_request": "Data Analyst, Bangalore", "require_plan_approval": True},
        )
        assert r_p2.status_code == 200
        assert r_p2.json()["status"] == "interrupted"
        p2_tid = r_p2.json()["thread_id"]

        r_422 = client.post(
            "/api/scout/resume",
            json={"thread_id": p2_tid, "resume_value": {"title_variants": []}},
        )
        assert r_422.status_code == 422
