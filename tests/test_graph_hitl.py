"""Offline LangGraph workflow tests for clear routing, HITL pauses, and Store memory."""

from __future__ import annotations

import uuid
from unittest.mock import patch

from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from src.config import MAX_CONCURRENCY
from src.graph.nodes import _record_recent_location, _save_user_prefs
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


def _sample_postings(count: int, *, country: str = "in") -> list[dict]:
    """Generate distinct normalized postings for mocked graph runs."""
    loc = "Bangalore, IN" if country == "in" else "Austin, TX"
    return [
        make_posting(
            posting_id=f"p-{i}",
            title=f"Data Analyst {i}",
            company=f"Company {i % 5}",
            location=loc,
            description="Python, SQL, Power BI",
        )
        for i in range(count)
    ]


def test_clear_request_bypasses_both_hitl_pauses() -> None:
    """Clear request skips Pause #1 and Pause #2 and produces JSON + Markdown."""
    graph = compile_scout_graph()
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

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": _sample_postings(20, country="in"),
            "provider_used": "jobdatalake",
            "count": 20,
            "errors": [],
        }
        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": MAX_CONCURRENCY}
        result = graph.invoke(
            {"raw_request": "Data Analyst, Bangalore", "require_plan_approval": False},
            config=config,
        )

    assert not graph.get_state(config).interrupts
    brief = result["market_brief_json"]
    assert brief["run_notes"]["questions_asked"] == []
    assert brief["run_notes"]["postings_analyzed"] == 20
    assert "# Talent Market Brief: Data Analyst — Bangalore" in result["market_brief_md"]


def test_ambiguous_request_pause1_and_resume_same_thread() -> None:
    """Ambiguous request pauses at clarify_node and resumes cleanly on same thread_id."""
    graph = compile_scout_graph()
    questions = ["What engineering discipline?", "Which city in Texas?"]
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
        brief=make_default_brief(role="Software Engineer", location="Austin, Texas", currency="USD"),
    )

    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}, "max_concurrency": MAX_CONCURRENCY}

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": _sample_postings(20, country="us"),
            "provider_used": "jobdatalake",
            "count": 20,
            "errors": [],
        }
        graph.invoke(
            {"raw_request": "Engineer, Texas", "require_plan_approval": False},
            config=config,
        )
        snapshot = graph.get_state(config)
        assert snapshot.interrupts
        pause_payload = snapshot.interrupts[0].value
        assert pause_payload["pause_type"] == "clarification"
        assert pause_payload["questions"] == questions

        resumed = graph.invoke(
            Command(resume="Software Engineer in Austin, Texas"),
            config=config,
        )

    assert not graph.get_state(config).interrupts
    brief = resumed["market_brief_json"]
    assert brief["role"] == "Software Engineer"
    assert brief["location"] == "Austin, Texas"
    assert brief["run_notes"]["questions_asked"] == questions
    assert brief["run_notes"]["answers_given"] == "Software Engineer in Austin, Texas"


def test_pause2_plan_edits_sync_state_currency_and_per_page() -> None:
    """Editing SearchPlan in Pause #2 syncs role, location, currency, and per_page."""
    graph = compile_scout_graph()
    fake_llm = build_fake_structured_llm(
        intake=IntakeExtraction(role="Data Analyst", location="Austin, TX", country_code="us"),
        clarity=ClarityAssessment(
            is_clear=True,
            role="Data Analyst",
            location="Austin, TX",
            country_code="us",
        ),
        search_plan=SearchPlan(
            title_variants=["Data Analyst"],
            location_query="Austin, TX",
            country_code="us",
            max_days_old=30,
            target_postings=60,
        ),
        brief=make_default_brief(role="Data Analyst", location="Austin, TX", currency="USD"),
    )

    seen_args: list[dict] = []

    def _fake_search(args: dict) -> dict:
        seen_args.append(dict(args))
        return {
            "postings": _sample_postings(20, country="gb"),
            "provider_used": "jobdatalake",
            "count": 20,
            "errors": [],
        }

    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": MAX_CONCURRENCY}

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.side_effect = _fake_search
        graph.invoke(
            {"raw_request": "Data Analyst in Austin, TX", "require_plan_approval": True},
            config=config,
        )
        snapshot = graph.get_state(config)
        assert snapshot.interrupts
        assert snapshot.interrupts[0].value["pause_type"] == "plan_approval"

        resumed = graph.invoke(
            Command(
                resume={
                    "title_variants": ["Senior BI Engineer"],
                    "location_query": "London",
                    "country_code": "gb",
                    "target_postings": 25,
                }
            ),
            config=config,
        )

    assert resumed["role"] == "Senior BI Engineer"
    assert resumed["location"] == "London"
    assert resumed["currency"] == "GBP"
    assert seen_args[0]["per_page"] == 25
    assert resumed["market_brief_json"]["role"] == "Senior BI Engineer"
    assert resumed["market_brief_json"]["location"] == "London"
    assert resumed["market_brief_json"]["currency"] == "GBP"


def test_long_term_store_persists_currency_across_threads() -> None:
    """InMemoryStore saves explicit currency on thread 1 and reloads it on thread 2."""
    shared_store = InMemoryStore()
    graph = compile_scout_graph(store=shared_store)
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

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=fake_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": _sample_postings(16, country="in"),
            "provider_used": "jobdatalake",
            "count": 16,
            "errors": [],
        }

        cfg1 = {"configurable": {"thread_id": "t1"}, "max_concurrency": MAX_CONCURRENCY}
        run1 = graph.invoke(
            {
                "raw_request": "Data Analyst, Bangalore",
                "user_id": "mem_user",
                "explicit_currency": "EUR",
                "require_plan_approval": False,
            },
            config=cfg1,
        )
        assert run1["currency"] == "EUR"
        assert "Saved preferred currency (EUR) to LangGraph Store" in run1["run_notes"]

        cfg2 = {"configurable": {"thread_id": "t2"}, "max_concurrency": MAX_CONCURRENCY}
        run2 = graph.invoke(
            {
                "raw_request": "Data Analyst, Bangalore",
                "user_id": "mem_user",
                "require_plan_approval": False,
            },
            config=cfg2,
        )

    assert run2["currency"] == "EUR"
    assert "Loaded preferred currency (EUR) from LangGraph Store" in run2["run_notes"]
    assert run2["market_brief_json"]["currency"] == "EUR"


def test_recent_locations_cap_dedup_and_currency_preservation() -> None:
    """_record_recent_location dedupes case-insensitively, caps at 3, and preserves currency."""
    store = InMemoryStore()
    user_id = "csm_mru"

    _save_user_prefs(store, user_id, currency="EUR")
    _record_recent_location(store, user_id, "Bangalore", "in")
    _record_recent_location(store, user_id, "Austin, TX", "us")
    _record_recent_location(store, user_id, "London", "uk")

    item = store.get(("user_preferences", user_id), "defaults")
    assert item is not None
    assert item.value["currency"] == "EUR"
    assert item.value["recent_locations"] == [
        {"location": "London", "country_code": "gb"},
        {"location": "Austin, TX", "country_code": "us"},
        {"location": "Bangalore", "country_code": "in"},
    ]

    # Case-insensitive duplicate moves to front instead of creating a duplicate row.
    deduped = _record_recent_location(store, user_id, "bangalore", "in")
    assert deduped == [
        {"location": "bangalore", "country_code": "in"},
        {"location": "London", "country_code": "gb"},
        {"location": "Austin, TX", "country_code": "us"},
    ]

    # 4th distinct market evicts the oldest ("Austin, TX") and preserves currency.
    capped = _record_recent_location(store, user_id, "Singapore", "sg")
    assert capped == [
        {"location": "Singapore", "country_code": "sg"},
        {"location": "bangalore", "country_code": "in"},
        {"location": "London", "country_code": "gb"},
    ]

    # Non-specific values are ignored without clobbering stored history.
    assert _record_recent_location(store, user_id, "any", "us") == capped
    assert _record_recent_location(store, user_id, "  ", "us") == capped
    stored = store.get(("user_preferences", user_id), "defaults")
    assert stored is not None and stored.value["currency"] == "EUR"


def test_history_aware_pause1_no_silent_autofill_and_user_isolation() -> None:
    """Prior markets surface as Pause #1 hints for same user without silent auto-fill."""
    shared_store = InMemoryStore()
    graph = compile_scout_graph(store=shared_store)
    clarity_prompts: list[str] = []

    scenario = {"mode": "bangalore"}

    def _dynamic_llm(schema, temperature=0.0):
        from unittest.mock import MagicMock
        from src.schemas import MarketBrief

        mock = MagicMock()
        mode = scenario["mode"]
        if schema is IntakeExtraction:
            if mode == "bangalore":
                mock.invoke.return_value = IntakeExtraction(
                    role="Data Analyst", location="Bangalore", country_code="in"
                )
            elif mode == "austin":
                mock.invoke.return_value = IntakeExtraction(
                    role="Backend Engineer", location="Austin, Texas", country_code="us"
                )
            else:
                mock.invoke.return_value = IntakeExtraction(
                    role="Product Manager", location="", country_code="us"
                )
        elif schema is ClarityAssessment:
            if mode == "bangalore":
                mock.invoke.return_value = ClarityAssessment(
                    is_clear=True, role="Data Analyst", location="Bangalore", country_code="in"
                )
            elif mode == "austin":
                mock.invoke.return_value = ClarityAssessment(
                    is_clear=True,
                    role="Backend Engineer",
                    location="Austin, Texas",
                    country_code="us",
                )
            else:

                def _capture_clarity(messages):
                    clarity_prompts.append(str(messages[1].content))
                    return ClarityAssessment(
                        is_clear=False,
                        role="Product Manager",
                        location="",
                        country_code="us",
                        ambiguity_reason="No target city or market was specified.",
                        questions=["Which city or market would you like to target?"],
                    )

                mock.invoke.side_effect = _capture_clarity
        elif schema is SearchPlan:
            if mode == "bangalore":
                mock.invoke.return_value = SearchPlan(
                    title_variants=["Data Analyst"],
                    location_query="Bangalore",
                    country_code="in",
                )
            else:
                mock.invoke.return_value = SearchPlan(
                    title_variants=["Backend Engineer"],
                    location_query="Austin, Texas",
                    country_code="us",
                )
        elif schema is MarketBrief:
            mock.invoke.return_value = make_default_brief(
                role="Data Analyst" if mode == "bangalore" else "Backend Engineer",
                location="Bangalore" if mode == "bangalore" else "Austin, Texas",
                currency="INR" if mode == "bangalore" else "USD",
            )
        else:
            from src.schemas import BatchSkillExtraction, PostingSkills

            mock.invoke.side_effect = lambda msgs: BatchSkillExtraction(items=[])
        return mock

    with (
        patch("src.graph.nodes.get_structured_llm", side_effect=_dynamic_llm),
        patch("src.graph.nodes.get_tool_bound_llm", side_effect=build_fake_tool_llm()),
        patch("src.graph.nodes.search_jobs") as mock_search,
    ):
        mock_search.invoke.return_value = {
            "postings": _sample_postings(16, country="in"),
            "provider_used": "jobdatalake",
            "count": 16,
            "errors": [],
        }

        # Thread 1a & 1b: seed two concrete hubs for csm_hist
        graph.invoke(
            {"raw_request": "Data Analyst, Bangalore", "user_id": "csm_hist"},
            config={"configurable": {"thread_id": "hist-1a"}, "max_concurrency": MAX_CONCURRENCY},
        )
        scenario["mode"] = "austin"
        mock_search.invoke.return_value = {
            "postings": _sample_postings(16, country="us"),
            "provider_used": "jobdatalake",
            "count": 16,
            "errors": [],
        }
        graph.invoke(
            {"raw_request": "Backend Engineer, Austin, Texas", "user_id": "csm_hist"},
            config={"configurable": {"thread_id": "hist-1b"}, "max_concurrency": MAX_CONCURRENCY},
        )

        # Thread 2: omitted-location request for same user_id="csm_hist" MUST still pause
        scenario["mode"] = "pm_missing_loc"
        cfg_t2 = {"configurable": {"thread_id": "hist-2"}, "max_concurrency": MAX_CONCURRENCY}
        graph.invoke(
            {"raw_request": "Product Manager", "user_id": "csm_hist"},
            config=cfg_t2,
        )
        snap_t2 = graph.get_state(cfg_t2)
        assert snap_t2.interrupts
        pause_t2 = snap_t2.interrupts[0].value
        assert pause_t2["pause_type"] == "clarification"
        assert snap_t2.values["location"] == ""  # Never silently auto-filled!
        assert "Austin, Texas, Bangalore" in pause_t2["questions"][0]
        assert "Recently searched: Austin, Texas, Bangalore" in pause_t2["questions"][0]
        assert any(
            "Surfaced recent locations (Austin, Texas, Bangalore)" in n
            for n in snap_t2.values["run_notes"]
        )
        assert "User's recently searched markets: Austin, Texas, Bangalore" in clarity_prompts[0]

        # Thread 3: different user_id="csm_other" gets zero hints from csm_hist
        cfg_t3 = {"configurable": {"thread_id": "hist-3"}, "max_concurrency": MAX_CONCURRENCY}
        graph.invoke(
            {"raw_request": "Product Manager", "user_id": "csm_other"},
            config=cfg_t3,
        )
        snap_t3 = graph.get_state(cfg_t3)
        assert snap_t3.interrupts
        pause_t3 = snap_t3.interrupts[0].value
        assert pause_t3["pause_type"] == "clarification"
        assert "Recently searched" not in pause_t3["questions"][0]
        assert "Austin" not in pause_t3["questions"][0]
        assert "Bangalore" not in pause_t3["questions"][0]
        assert snap_t3.values["recent_locations"] == []
        assert "recently searched markets" not in clarity_prompts[1]
