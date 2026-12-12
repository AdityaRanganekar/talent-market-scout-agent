"""LangGraph StateGraph compilation for the Talent Market Scout Agent."""

from __future__ import annotations

from typing import Optional

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

from src.graph.nodes import (
    aggregate_metrics_node,
    analyze_batch_node,
    assess_clarity_node,
    broaden_search_node,
    clarify_node,
    fetch_postings_node,
    intake_node,
    plan_search_node,
    review_plan_node,
    write_brief_node,
)
from src.graph.routers import (
    route_clarity,
    route_plan_approval,
    route_posting_count,
)
from src.state import ScoutState


def compile_scout_graph(
    checkpointer: Optional[BaseCheckpointSaver] = None,
    store: Optional[BaseStore] = None,
):
    """Build and compile the Talent Market Scout StateGraph with checkpointer and store."""
    resolved_checkpointer = checkpointer if checkpointer is not None else MemorySaver()
    resolved_store = store if store is not None else InMemoryStore()

    builder = StateGraph(ScoutState)
    builder.add_node("intake_node", intake_node)
    builder.add_node("assess_clarity_node", assess_clarity_node)
    builder.add_node("clarify_node", clarify_node)
    builder.add_node("plan_search_node", plan_search_node)
    builder.add_node("review_plan_node", review_plan_node)
    builder.add_node("fetch_postings_node", fetch_postings_node)
    builder.add_node("broaden_search_node", broaden_search_node)
    builder.add_node("analyze_batch_node", analyze_batch_node)
    builder.add_node("aggregate_metrics_node", aggregate_metrics_node)
    builder.add_node("write_brief_node", write_brief_node)

    builder.add_edge(START, "intake_node")
    builder.add_edge("intake_node", "assess_clarity_node")
    builder.add_conditional_edges(
        "assess_clarity_node",
        route_clarity,
        ["clarify_node", "plan_search_node"],
    )
    builder.add_edge("clarify_node", "plan_search_node")
    builder.add_conditional_edges(
        "plan_search_node",
        route_plan_approval,
        ["review_plan_node", "fetch_postings_node"],
    )
    builder.add_edge("review_plan_node", "fetch_postings_node")
    builder.add_conditional_edges(
        "fetch_postings_node",
        route_posting_count,
        ["broaden_search_node", "aggregate_metrics_node", "analyze_batch_node"],
    )
    builder.add_edge("broaden_search_node", "fetch_postings_node")
    builder.add_edge("analyze_batch_node", "aggregate_metrics_node")
    builder.add_edge("aggregate_metrics_node", "write_brief_node")
    builder.add_edge("write_brief_node", END)

    return builder.compile(checkpointer=resolved_checkpointer, store=resolved_store)
