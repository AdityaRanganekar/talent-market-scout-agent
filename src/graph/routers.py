"""Conditional edge routers and parallel batch Send fan-out builders."""

from __future__ import annotations

from typing import Literal, Union

from langgraph.types import Send

from src.config import BATCH_SIZE, MAX_RETRIES, MIN_POSTINGS
from src.state import ScoutState


def route_clarity(state: ScoutState) -> Literal["clarify_node", "plan_search_node"]:
    """Route clear requests to search planning and ambiguous ones to HITL Pause #1."""
    if state.get("is_clear"):
        return "plan_search_node"
    return "clarify_node"


def route_plan_approval(
    state: ScoutState,
) -> Literal["review_plan_node", "fetch_postings_node"]:
    """Route to HITL Pause #2 only when plan approval is enabled and not yet granted."""
    if state.get("require_plan_approval") and not state.get("plan_approved"):
        return "review_plan_node"
    return "fetch_postings_node"


def dispatch_batches(state: ScoutState) -> list[Send]:
    """Split deduplicated postings into bounded Send payloads for parallel skill extraction."""
    postings = state.get("raw_postings") or []
    role = state.get("role") or ""
    sends: list[Send] = []
    for batch_idx, start in enumerate(range(0, len(postings), BATCH_SIZE)):
        chunk = postings[start : start + BATCH_SIZE]
        sends.append(
            Send(
                "analyze_batch_node",
                {
                    "batch_id": batch_idx,
                    "role": role,
                    "postings": chunk,
                },
            )
        )
    return sends


def route_posting_count(
    state: ScoutState,
) -> Union[Literal["broaden_search_node", "aggregate_metrics_node"], list[Send]]:
    """Broaden if sample is thin and retries remain; otherwise fan out or aggregate."""
    postings = state.get("raw_postings") or []
    retry_count = int(state.get("retry_count", 0))

    if len(postings) < MIN_POSTINGS and retry_count < MAX_RETRIES:
        return "broaden_search_node"
    if not postings:
        return "aggregate_metrics_node"
    return dispatch_batches(state)
