"""LangGraph state definitions for the Talent Market Scout Agent."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Optional, TypedDict


class ScoutState(TypedDict, total=False):
    """Shared state passed across the main LangGraph workflow.

    Note on list reducers:
        - ``batch_skill_extractions`` uses ``operator.add`` because concurrent
          ``Send(...)`` workers fan back into this key in the same superstep.
        - ``api_errors`` and ``run_notes`` intentionally use explicit list
          replacement (no ``operator.add``) so retry loops and multi-turn thread
          runs can clear or deduplicate entries cleanly without unbounded append.
    """

    # 1. Intake & Memory
    user_id: str  # Stable user identifier for cross-session InMemoryStore lookups
    raw_request: str  # Original natural-language hiring request from user
    role: str  # Normalized target job title
    location: str  # Target city, region, or country label
    country_code: str  # Lowercase 2-letter ISO country code (e.g., "us", "in")
    seniority: Optional[str]  # Optional seniority filter (e.g., "Senior", "Mid-level")
    work_mode: Optional[str]  # Optional work mode filter (e.g., "Remote", "Hybrid")
    currency: str  # Resolved 3-letter reporting currency code (e.g., "USD", "INR")
    explicit_currency: Optional[str]  # User-requested currency override, if stated
    recent_locations: list[dict[str, str]]  # MRU list (<= 3) of prior markets from Store

    # 2. HITL Controls
    is_clear: bool  # True when intake extracted enough signal to build a search plan
    ambiguity_reason: Optional[str]  # Short explanation of what needs clarification
    clarifying_questions: list[str]  # 1-3 focused questions shown at HITL interrupt
    clarification_answers: Optional[str]  # Raw user reply resumed via Command(resume=...)
    require_plan_approval: bool  # Whether to pause for HITL search plan approval
    plan_approved: bool  # Outcome of plan-review interrupt before fetching jobs

    # 3. Search & Retry Loop
    search_plan: dict[str, Any]  # Serialized SearchPlan driving jobs API queries
    retry_count: int  # Number of query-broadening retries executed so far
    broaden_history: list[str]  # Human-readable log of query adjustments per retry
    raw_postings: list[dict[str, Any]]  # Normalized job postings returned by jobs API
    api_errors: list[str]  # Explicit list replacement for API error messages

    # 4. Parallel Batch Fan-In
    batch_skill_extractions: Annotated[
        list[dict[str, Any]], operator.add
    ]  # Reducer-backed list merging parallel Send(...) skill extraction outputs

    # 5. Outputs & Audit
    computed_metrics: dict[str, Any]  # Deterministic Python analytics payload
    market_brief_json: dict[str, Any]  # Serialized MarketBrief structured output
    market_brief_md: str  # Final rendered Markdown market brief
    run_notes: list[str]  # Explicit list replacement for audit/execution notes


class BatchState(TypedDict):
    """Isolated payload passed to each parallel skill-extraction worker via Send."""

    batch_id: int  # Zero-based batch index for tracing and deterministic sorting
    role: str  # Target role context to anchor skill extraction
    postings: list[dict[str, Any]]  # Bounded slice of postings (<= BATCH_SIZE)
