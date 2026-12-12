"""LangGraph node implementations for the Talent Market Scout Agent."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.store.base import BaseStore
from langgraph.types import interrupt

from src.analysis.dedupe import deduplicate_postings
from src.analysis.metrics import compute_all_metrics
from src.analysis.renderer import render_market_brief_markdown
from src.analysis.skills import extract_skills_regex
from src.config import (
    COUNTRY_CURRENCY_MAP,
    DESCRIPTION_SNIPPET_CHARS,
    JOBS_API_RESULTS_PER_PAGE,
    MIN_POSTINGS,
)
from src.llm import get_structured_llm, get_tool_bound_llm
from src.schemas import (
    BatchSkillExtraction,
    ClarityAssessment,
    ClarificationResolution,
    IntakeExtraction,
    MarketBrief,
    MarketInsight,
    SearchPlan,
)
from src.state import BatchState, ScoutState
from src.tools.jobs import search_jobs

_SENIORITY_PATTERN = re.compile(
    r"\b(?:senior|sr\.?|staff|principal|lead|junior|jr\.?|mid[-\s]?level|mid|entry[-\s]?level|entry|i{1,3})\b",
    re.IGNORECASE,
)
_NON_SPECIFIC_LOCATIONS = frozenset(
    {"", "any", "unknown", "n/a", "na", "unspecified", "none", "not specified"}
)
_LOCATION_QUESTION_HINTS = (
    "location",
    "city",
    "cities",
    "market",
    "where",
    "region",
    "country",
    "area",
    "hub",
    "state",
)
_RECENT_LOCATIONS_CAP = 3


def _normalize_country_code(code: Optional[str], fallback: str = "us") -> str:
    """Normalize 2-letter country codes and map common aliases like 'uk' -> 'gb'."""
    cleaned = (code or fallback).strip().lower()
    if cleaned == "uk":
        return "gb"
    return cleaned or fallback


def _merge_notes(existing: Optional[list[str]], *additions: str) -> list[str]:
    """Append non-empty audit notes onto existing run_notes without duplicates."""
    merged: list[str] = list(existing or [])
    for note in additions:
        cleaned = (note or "").strip()
        if cleaned and cleaned not in merged:
            merged.append(cleaned)
    return merged


def _get_user_prefs(store: Optional[BaseStore], user_id: str) -> dict[str, Any]:
    """Read the user's persisted preference dict from LangGraph Store safely."""
    if store is None or not user_id:
        return {}
    item = store.get(("user_preferences", user_id), "defaults")
    if item is not None and isinstance(item.value, dict):
        return dict(item.value)
    return {}


def _save_user_prefs(
    store: Optional[BaseStore],
    user_id: str,
    **updates: Any,
) -> dict[str, Any]:
    """Merge updates into existing user preferences without clobbering sibling keys."""
    merged = _get_user_prefs(store, user_id)
    merged.update(updates)
    if store is not None and user_id:
        store.put(("user_preferences", user_id), "defaults", merged)
    return merged


def _extract_recent_locations(prefs: dict[str, Any]) -> list[dict[str, str]]:
    """Sanitize persisted recent_locations into a bounded list of {location, country_code}."""
    raw_list = prefs.get("recent_locations")
    if not isinstance(raw_list, list):
        return []
    cleaned: list[dict[str, str]] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        loc = str(item.get("location") or "").strip()
        cc = _normalize_country_code(str(item.get("country_code") or ""), "")
        if loc and loc.lower() not in _NON_SPECIFIC_LOCATIONS:
            cleaned.append({"location": loc, "country_code": cc})
    return cleaned[:_RECENT_LOCATIONS_CAP]


def _record_recent_location(
    store: Optional[BaseStore],
    user_id: str,
    location: str,
    country_code: str,
) -> list[dict[str, str]]:
    """Prepend a resolved target market to MRU history (deduped, max 3) merge-safely."""
    cleaned_user = (user_id or "").strip()
    existing = _extract_recent_locations(_get_user_prefs(store, cleaned_user))
    if store is None or not cleaned_user:
        return existing

    cleaned_loc = (location or "").strip()
    if cleaned_loc.lower() in _NON_SPECIFIC_LOCATIONS:
        return existing

    cleaned_cc = _normalize_country_code(country_code, "")
    dedup_key = (cleaned_loc.lower(), cleaned_cc)
    entry = {"location": cleaned_loc, "country_code": cleaned_cc}

    remaining = [
        item
        for item in existing
        if (item["location"].lower(), item["country_code"]) != dedup_key
    ]
    updated = [entry, *remaining][:_RECENT_LOCATIONS_CAP]
    _save_user_prefs(store, cleaned_user, recent_locations=updated)
    return updated


def intake_node(state: ScoutState, *, store: BaseStore) -> dict[str, Any]:
    """Extract initial parameters and load currency + recent_locations from Store."""
    raw_request = state["raw_request"]
    extractor = get_structured_llm(IntakeExtraction)
    extracted: IntakeExtraction = extractor.invoke(
        [
            SystemMessage(
                content=(
                    "Extract target job role, location, lowercase 2-letter country code "
                    "(use 'gb' for UK), optional seniority, optional work mode, and any "
                    "explicitly stated 3-letter ISO currency code from the user's request."
                )
            ),
            HumanMessage(content=raw_request),
        ]
    )

    country_code = _normalize_country_code(extracted.country_code, "us")
    user_id = (state.get("user_id") or "default_user").strip() or "default_user"
    prefs = _get_user_prefs(store, user_id)
    recent_locations = _extract_recent_locations(prefs)

    explicit = (
        state.get("explicit_currency") or extracted.explicit_currency or ""
    ).strip().upper() or None

    notes: list[str] = []
    if explicit:
        currency = explicit
        _save_user_prefs(store, user_id, currency=currency)
        notes = _merge_notes(notes, f"Saved preferred currency ({currency}) to LangGraph Store")
    else:
        stored_currency = prefs.get("currency")
        if stored_currency and str(stored_currency).strip():
            currency = str(stored_currency).strip().upper()
            notes = _merge_notes(
                notes, f"Loaded preferred currency ({currency}) from LangGraph Store"
            )
        else:
            currency = COUNTRY_CURRENCY_MAP.get(country_code, "USD")

    return {
        "user_id": user_id,
        "role": extracted.role.strip(),
        "location": extracted.location.strip(),
        "country_code": country_code,
        "seniority": extracted.seniority,
        "work_mode": extracted.work_mode,
        "explicit_currency": explicit,
        "currency": currency,
        "recent_locations": recent_locations,
        "clarifying_questions": [],
        "clarification_answers": None,
        "ambiguity_reason": None,
        "retry_count": 0,
        "broaden_history": [],
        "raw_postings": [],
        "api_errors": [],
        "plan_approved": False,
        "require_plan_approval": bool(state.get("require_plan_approval", False)),
        "run_notes": notes,
    }


def assess_clarity_node(state: ScoutState) -> dict[str, Any]:
    """Assess whether role and location are specific enough, surfacing recent hubs as hints."""
    assessor = get_structured_llm(ClarityAssessment)
    recent_locations = state.get("recent_locations") or []
    recent_labels = list(
        dict.fromkeys(
            str(item.get("location") or "").strip()
            for item in recent_locations
            if isinstance(item, dict) and str(item.get("location") or "").strip()
        )
    )
    labels_str = ", ".join(recent_labels)

    prompt = (
        f"Original request: {state.get('raw_request', '')}\n"
        f"Extracted role: {state.get('role', '')}\n"
        f"Extracted location: {state.get('location', '')}\n"
        f"Country code: {state.get('country_code', 'us')}\n"
        f"Seniority: {state.get('seniority')}\n"
        f"Work mode: {state.get('work_mode')}"
    )
    if labels_str:
        prompt += f"\nUser's recently searched markets: {labels_str}"

    assessment: ClarityAssessment = assessor.invoke(
        [
            SystemMessage(
                content=(
                    "Determine if this hiring request is clear enough to search.\n"
                    "Rules:\n"
                    "- Specific role + specific city, metro, or clear country target "
                    "(e.g., 'Data Analyst, Bangalore', 'Backend Engineer in Austin, TX') -> is_clear=True, questions=[].\n"
                    "- Broad generic role (e.g., 'Engineer', 'Developer', 'Manager') OR "
                    "broad state/region without a city (e.g., 'Texas', 'California') OR "
                    "missing/unspecified location (e.g., 'Product Manager') -> "
                    "is_clear=False with 1 to 3 concise, targeted clarifying questions.\n"
                    "- NEVER use recently searched markets to auto-fill a missing location or mark "
                    "an omitted-location request as is_clear=True; missing location MUST still trigger clarification.\n"
                    "- When is_clear=False and recently searched markets are provided, include them as "
                    "inline suggestions in your location question (e.g., 'Which city or market should we target? "
                    "(Recently searched: Bangalore, Austin, Texas)').\n"
                    "- Use lowercase 2-letter ISO country codes ('gb' for UK)."
                )
            ),
            HumanMessage(content=prompt),
        ]
    )

    questions = list(assessment.questions)
    notes = list(state.get("run_notes") or [])

    if not assessment.is_clear and recent_labels:
        already_mentions = any(
            lbl.lower() in q.lower() for q in questions for lbl in recent_labels
        )
        if not already_mentions:
            for idx, q in enumerate(questions):
                q_lower = q.lower()
                if any(hint in q_lower for hint in _LOCATION_QUESTION_HINTS):
                    questions[idx] = f"{q.rstrip()} (Recently searched: {labels_str})"
                    already_mentions = True
                    break
        if already_mentions:
            notes = _merge_notes(
                notes,
                f"Surfaced recent locations ({labels_str}) from LangGraph Store as clarification hints",
            )

    country_code = _normalize_country_code(
        assessment.country_code, state.get("country_code", "us")
    )
    return {
        "is_clear": assessment.is_clear,
        "role": assessment.role.strip(),
        "location": assessment.location.strip(),
        "country_code": country_code,
        "seniority": assessment.seniority,
        "work_mode": assessment.work_mode,
        "ambiguity_reason": assessment.ambiguity_reason,
        "clarifying_questions": questions,
        "run_notes": notes,
    }


def clarify_node(state: ScoutState) -> dict[str, Any]:
    """Pause via HITL interrupt() for clarifying answers and resolve into clean parameters."""
    user_response = interrupt(
        {
            "pause_type": "clarification",
            "reason": state.get("ambiguity_reason"),
            "questions": state.get("clarifying_questions", []),
        }
    )

    if isinstance(user_response, str):
        answers_str = user_response.strip()
    elif isinstance(user_response, (dict, list)):
        answers_str = json.dumps(user_response)
    else:
        answers_str = str(user_response or "").strip()

    resolver = get_structured_llm(ClarificationResolution)
    resolution: ClarificationResolution = resolver.invoke(
        [
            SystemMessage(
                content=(
                    "Merge the original hiring request, clarifying questions, and user reply "
                    "into resolved search parameters.\n"
                    "Vague-answer guardrail: If the user says 'any', 'not sure', 'skip', "
                    "leaves questions unanswered, or answers partially, choose sensible defaults "
                    "(such as a mainstream role specialization and major hiring hub), document "
                    "every fallback choice in assumptions_applied, and proceed cleanly."
                )
            ),
            HumanMessage(
                content=(
                    f"Original request: {state.get('raw_request', '')}\n"
                    f"Questions asked: {state.get('clarifying_questions', [])}\n"
                    f"User reply: {answers_str}"
                )
            ),
        ]
    )

    country_code = _normalize_country_code(
        resolution.country_code, state.get("country_code", "us")
    )
    existing_notes = list(state.get("run_notes") or [])
    notes = _merge_notes(existing_notes, *resolution.assumptions_applied)

    # Update currency only if neither explicit currency nor Store preference locked it.
    has_locked_currency = bool(state.get("explicit_currency")) or any(
        "LangGraph Store" in n for n in existing_notes
    )
    currency = (
        state["currency"]
        if has_locked_currency
        else COUNTRY_CURRENCY_MAP.get(country_code, state.get("currency", "USD"))
    )

    return {
        "role": resolution.role.strip(),
        "location": resolution.location.strip(),
        "country_code": country_code,
        "seniority": resolution.seniority,
        "work_mode": resolution.work_mode,
        "currency": currency,
        "clarification_answers": answers_str,
        "is_clear": True,
        "run_notes": notes,
    }


def plan_search_node(
    state: ScoutState,
    *,
    store: Optional[BaseStore] = None,
) -> dict[str, Any]:
    """Generate a structured SearchPlan and persist the resolved market into Store."""
    planner = get_structured_llm(SearchPlan)
    plan: SearchPlan = planner.invoke(
        [
            SystemMessage(
                content=(
                    "Create a focused SearchPlan for querying job boards.\n"
                    "Include 1 to 3 relevant title_variants ordered from primary title to "
                    "close industry equivalents, a concise location_query, lowercase 2-letter "
                    "country_code, max_days_old=30, and target_postings=60."
                )
            ),
            HumanMessage(
                content=(
                    f"Role: {state.get('role', '')}\n"
                    f"Location: {state.get('location', '')}\n"
                    f"Country code: {state.get('country_code', 'us')}\n"
                    f"Seniority: {state.get('seniority')}\n"
                    f"Work mode: {state.get('work_mode')}"
                )
            ),
        ]
    )

    plan_dict = plan.model_dump()
    plan_dict["country_code"] = _normalize_country_code(
        plan_dict.get("country_code"), state.get("country_code", "us")
    )
    resolved_location = (
        str(state.get("location") or "").strip()
        or str(plan_dict.get("location_query") or "").strip()
    )
    recent_locations = _record_recent_location(
        store,
        str(state.get("user_id") or ""),
        resolved_location,
        plan_dict["country_code"],
    )
    return {"search_plan": plan_dict, "recent_locations": recent_locations}


def review_plan_node(
    state: ScoutState,
    *,
    store: Optional[BaseStore] = None,
) -> dict[str, Any]:
    """Pause via HITL interrupt() for optional search plan approval or edits."""
    current_plan = dict(state.get("search_plan") or {})
    decision = interrupt(
        {
            "pause_type": "plan_approval",
            "search_plan": current_plan,
        }
    )

    edits: dict[str, Any] = {}
    if isinstance(decision, dict):
        for key in (
            "title_variants",
            "location_query",
            "country_code",
            "max_days_old",
            "target_postings",
        ):
            if key in decision and decision[key] is not None:
                edits[key] = decision[key]
    elif isinstance(decision, str):
        text = decision.strip()
        if text.startswith("{"):
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                for key in (
                    "title_variants",
                    "location_query",
                    "country_code",
                    "max_days_old",
                    "target_postings",
                ):
                    if key in parsed and parsed[key] is not None:
                        edits[key] = parsed[key]

    merged_plan = {**current_plan, **edits}
    if "country_code" in merged_plan:
        merged_plan["country_code"] = _normalize_country_code(
            merged_plan["country_code"], state.get("country_code", "us")
        )
    validated = SearchPlan(**merged_plan).model_dump()

    prior_notes = list(state.get("run_notes") or [])
    if edits:
        notes = _merge_notes(
            prior_notes,
            f"User edited search plan fields during HITL approval: {sorted(edits.keys())}",
        )
    else:
        notes = _merge_notes(prior_notes, "Search plan approved by user via HITL review")

    update: dict[str, Any] = {
        "search_plan": validated,
        "country_code": validated["country_code"],
        "plan_approved": True,
        "run_notes": notes,
    }
    if "title_variants" in edits and validated["title_variants"]:
        update["role"] = validated["title_variants"][0]
    if "location_query" in edits and validated["location_query"].strip():
        update["location"] = validated["location_query"].strip()
    if "country_code" in edits:
        has_locked_currency = bool(state.get("explicit_currency")) or any(
            "LangGraph Store" in n for n in prior_notes
        )
        if not has_locked_currency:
            update["currency"] = COUNTRY_CURRENCY_MAP.get(
                validated["country_code"], state.get("currency", "USD")
            )
    if "location_query" in edits or "country_code" in edits:
        resolved_loc = (
            validated["location_query"].strip()
            if "location_query" in edits
            else str(state.get("location") or validated.get("location_query") or "").strip()
        )
        if resolved_loc:
            update["recent_locations"] = _record_recent_location(
                store,
                str(state.get("user_id") or ""),
                resolved_loc,
                validated["country_code"],
            )

    return update


def fetch_postings_node(state: ScoutState) -> dict[str, Any]:
    """Use tool-bound LLM to invoke search_jobs (with deterministic fallback), then dedupe."""
    plan = state.get("search_plan") or {}
    variants = list(plan.get("title_variants") or [state.get("role", "")])
    location_query = str(plan.get("location_query") or "")
    country_code = _normalize_country_code(
        plan.get("country_code"), state.get("country_code", "us")
    )
    max_days_old = int(plan.get("max_days_old") or 30)
    per_page = max(10, min(int(plan.get("target_postings") or JOBS_API_RESULTS_PER_PAGE), 100))

    notes = list(state.get("run_notes") or [])
    tool_calls: list[dict[str, Any]] = []
    try:
        tool_llm = get_tool_bound_llm([search_jobs])
        ai_msg = tool_llm.invoke(
            [
                SystemMessage(
                    content=(
                        "You must call the search_jobs tool using the provided SearchPlan. "
                        "Issue one search_jobs call per unique title variant (at most 2 calls) "
                        f"using the exact location_query, country_code, max_days_old, and per_page={per_page}."
                    )
                ),
                HumanMessage(content=f"SearchPlan: {json.dumps(plan)}"),
            ]
        )
        tool_calls = [
            tc for tc in (getattr(ai_msg, "tool_calls", None) or []) if tc.get("name") == "search_jobs"
        ]
    except Exception as exc:
        notes = _merge_notes(
            notes, f"Tool-bound LLM call failed ({type(exc).__name__}); using deterministic search_jobs fallback"
        )

    if not tool_calls:
        tool_calls = [
            {
                "name": "search_jobs",
                "args": {
                    "query": variants[0],
                    "location": location_query,
                    "country_code": country_code,
                    "page": 1,
                    "max_days_old": max_days_old,
                    "per_page": per_page,
                },
            }
        ]
        notes = _merge_notes(notes, "Deterministic search_jobs fallback invoked (0 LLM tool calls)")

    fetched_postings: list[dict[str, Any]] = []
    providers_seen: list[str] = []
    new_errors: list[str] = []

    for tc in tool_calls:
        raw_args = dict(tc.get("args") or {})
        raw_args.setdefault("query", variants[0])
        raw_args.setdefault("location", location_query)
        raw_args.setdefault("country_code", country_code)
        raw_args.setdefault("max_days_old", max_days_old)
        raw_args.setdefault("per_page", per_page)
        result = search_jobs.invoke(raw_args)
        postings = result.get("postings") or []
        fetched_postings.extend(postings)
        provider = str(result.get("provider_used") or "none")
        if provider != "none" and provider not in providers_seen:
            providers_seen.append(provider)
        new_errors.extend(result.get("errors") or [])

    combined = list(state.get("raw_postings") or []) + fetched_postings
    unique_postings, removed_count = deduplicate_postings(combined)
    api_errors = list(state.get("api_errors") or []) + new_errors

    provider_label = ", ".join(providers_seen) if providers_seen else "none"
    notes = _merge_notes(
        notes,
        (
            f"Fetch pass (retry={state.get('retry_count', 0)}): fetched {len(fetched_postings)} "
            f"postings via [{provider_label}]; {len(unique_postings)} unique after removing "
            f"{removed_count} duplicate(s)."
        ),
    )

    return {
        "raw_postings": unique_postings,
        "api_errors": api_errors,
        "run_notes": notes,
    }


def broaden_search_node(state: ScoutState) -> dict[str, Any]:
    """Progressively widen title/recency/location on insufficient posting count."""
    next_retry = int(state.get("retry_count", 0)) + 1
    plan = dict(state.get("search_plan") or {})
    variants = list(plan.get("title_variants") or [state.get("role", "")])

    if next_retry == 1:
        relaxed: list[str] = []
        for variant in variants:
            stripped = " ".join(_SENIORITY_PATTERN.sub("", variant).split()).strip(" -–,")
            candidate = stripped or variant.strip()
            if candidate and candidate not in relaxed:
                relaxed.append(candidate)
        if not relaxed:
            relaxed = [state.get("role", "")]
        plan["title_variants"] = relaxed[:3]
        plan["max_days_old"] = max(int(plan.get("max_days_old") or 30), 60)
        reason = (
            f"Retry 1: relaxed seniority modifiers -> titles={plan['title_variants']}, "
            f"max_days_old={plan['max_days_old']}."
        )
    else:
        plan["location_query"] = ""
        plan["max_days_old"] = max(int(plan.get("max_days_old") or 60), 90)
        reason = (
            f"Retry {next_retry}: widened location to country-wide "
            f"('{plan.get('country_code', state.get('country_code', 'us'))}') and "
            f"max_days_old={plan['max_days_old']}."
        )

    validated = SearchPlan(**plan).model_dump()
    history = list(state.get("broaden_history") or []) + [reason]
    notes = _merge_notes(state.get("run_notes"), reason)

    return {
        "retry_count": next_retry,
        "search_plan": validated,
        "broaden_history": history,
        "run_notes": notes,
    }


def analyze_batch_node(state: BatchState) -> dict[str, Any]:
    """Extract grounded skills per posting in parallel Send batch with regex safety net."""
    postings = state.get("postings") or []
    role = state.get("role", "")
    batch_id = state.get("batch_id", 0)

    prepared: list[tuple[str, str, str]] = []
    prompt_lines: list[str] = []
    for idx, posting in enumerate(postings):
        pid = str(posting.get("id") or f"batch-{batch_id}-idx-{idx}")
        title = str(posting.get("title") or "").strip()
        desc = str(posting.get("description") or "").strip()[:DESCRIPTION_SNIPPET_CHARS]
        prepared.append((pid, title, desc))
        prompt_lines.append(f"- posting_id: {pid} | title: {title} | text: {desc}")

    extracted_by_id: dict[str, list[str]] = {}
    if prepared:
        try:
            extractor = get_structured_llm(BatchSkillExtraction)
            batch_result: BatchSkillExtraction = extractor.invoke(
                [
                    SystemMessage(
                        content=(
                            "Extract concrete technical, analytical, and domain skills explicitly "
                            "present in each posting's title or text. Return one item per posting_id "
                            "using canonical skill names only; never invent skills not supported by the text."
                        )
                    ),
                    HumanMessage(
                        content=f"Target role: {role}\nPostings:\n" + "\n".join(prompt_lines)
                    ),
                ]
            )
            for item in batch_result.items:
                item_id = str(item.posting_id or "").strip()
                if item_id:
                    extracted_by_id[item_id] = list(item.skills)
        except Exception:
            extracted_by_id = {}

    batch_outputs: list[dict[str, Any]] = []
    for pid, title, desc in prepared:
        if pid in extracted_by_id:
            skills = extracted_by_id[pid]
        else:
            skills = extract_skills_regex(f"{title} {desc}")
        batch_outputs.append({"posting_id": pid, "skills": skills})

    return {"batch_skill_extractions": batch_outputs}


def aggregate_metrics_node(state: ScoutState) -> dict[str, Any]:
    """Compute all quantitative metrics deterministically in Python."""
    postings = state.get("raw_postings") or []
    batch_extractions = state.get("batch_skill_extractions") or []
    currency = state.get("currency") or "USD"
    country_code = state.get("country_code") or "us"

    computed = compute_all_metrics(
        postings=postings,
        batch_extractions=batch_extractions,
        target_currency=currency,
        country_code=country_code,
    )

    notes = _merge_notes(
        state.get("run_notes"),
        *(computed.get("compensation", {}).get("assumptions") or []),
    )
    total = int(computed.get("total_postings", 0))
    if total < MIN_POSTINGS:
        notes = _merge_notes(
            notes,
            (
                f"Low sample warning: analyzed {total} unique postings (< {MIN_POSTINGS} threshold) "
                f"after {state.get('retry_count', 0)} retries; confidence is constrained."
            ),
        )

    return {
        "computed_metrics": computed,
        "run_notes": notes,
    }


def write_brief_node(state: ScoutState) -> dict[str, Any]:
    """Synthesize a grounded MarketBrief from deterministic metrics and render Markdown."""
    computed = state.get("computed_metrics") or {}
    role = state.get("role") or ""
    location = state.get("location") or ""
    currency = state.get("currency") or "USD"
    questions = list(state.get("clarifying_questions") or [])
    answers = state.get("clarification_answers")
    retry_count = int(state.get("retry_count", 0))
    run_notes = list(state.get("run_notes") or [])
    api_errors = list(state.get("api_errors") or [])

    writer = get_structured_llm(MarketBrief)
    brief: MarketBrief = writer.invoke(
        [
            SystemMessage(
                content=(
                    "Write a crisp, executive MarketBrief grounded strictly in computed_metrics.\n"
                    "Mandates:\n"
                    "- Cite ONLY numbers present in computed_metrics (never invent counts, salaries, or skills).\n"
                    "- Produce exactly 3 insights covering 'Demand & Volume', 'Compensation', and 'Skills'.\n"
                    "- If disclosed_count == 0, NEVER fabricate salary figures or bands; state that "
                    "compensation was undisclosed in fetched postings.\n"
                    "- Match confidence tags strictly to computed_metrics.confidence."
                )
            ),
            HumanMessage(
                content=json.dumps(
                    {
                        "role": role,
                        "location": location,
                        "currency": currency,
                        "computed_metrics": computed,
                        "clarifying_questions": questions,
                        "clarification_answers": answers,
                        "retries_used": retry_count,
                        "run_notes": run_notes,
                        "api_errors": api_errors,
                    }
                )
            ),
        ]
    )

    # Deterministic post-guardrails: enforce exact counts, confidence tags, and run metadata.
    comp = computed.get("compensation") or {}
    conf = computed.get("confidence") or {}
    total_postings = int(computed.get("total_postings", 0))
    disclosed_count = int(comp.get("disclosed_count", 0))

    brief.role = role or brief.role
    brief.location = location or brief.location
    brief.currency = currency or brief.currency

    dim_conf_map = {
        "Demand & Volume": (conf.get("demand", "Low"), total_postings),
        "Compensation": (conf.get("compensation", "Low"), disclosed_count),
        "Skills": (conf.get("skills", "Low"), total_postings),
    }
    for insight in brief.insights:
        if insight.dimension in dim_conf_map:
            forced_conf, forced_count = dim_conf_map[insight.dimension]
            insight.confidence = forced_conf  # type: ignore[assignment]
            insight.posting_count = forced_count

    existing_dims = {insight.dimension for insight in brief.insights}
    for dim in ("Demand & Volume", "Compensation", "Skills"):
        if dim not in existing_dims:
            forced_conf, forced_count = dim_conf_map[dim]
            brief.insights.append(
                MarketInsight(
                    dimension=dim,  # type: ignore[arg-type]
                    finding="Insufficient data in fetched postings.",
                    confidence=forced_conf,  # type: ignore[arg-type]
                    posting_count=forced_count,
                    evidence_note="Insufficient data in fetched postings.",
                )
            )

    if disclosed_count == 0:
        brief.recommendations.recommended_salary_band = (
            "Undisclosed in fetched postings (insufficient compensation data)"
        )
    if not computed.get("skills"):
        brief.recommendations.top_skills_to_lead_with = []

    brief.run_notes.postings_analyzed = total_postings
    brief.run_notes.retries_used = retry_count
    brief.run_notes.questions_asked = questions
    brief.run_notes.answers_given = answers
    brief.run_notes.assumptions = _merge_notes(run_notes, *brief.run_notes.assumptions)

    brief_json = brief.model_dump()
    brief_md = render_market_brief_markdown(brief)
    return {
        "market_brief_json": brief_json,
        "market_brief_md": brief_md,
    }
