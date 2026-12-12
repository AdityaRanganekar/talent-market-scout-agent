"""FastAPI backend exposing the Talent Market Scout LangGraph workflow."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from langgraph.types import Command
from pydantic import BaseModel, Field, ValidationError, field_validator

from src.config import (
    FALLBACK_LLM_MODEL,
    FRONTEND_URL,
    MAX_CONCURRENCY,
    PRIMARY_LLM_MODEL,
)
from src.graph.workflow import compile_scout_graph

# Single shared compiled graph keeps MemorySaver checkpoints and InMemoryStore
# user preferences alive within a single-worker FastAPI process.
scout_graph = compile_scout_graph()

_LOCAL_ORIGINS: list[str] = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]


def _build_allowed_origins() -> list[str]:
    """Parse FRONTEND_URL (supports comma-separated origins) plus local dev defaults."""
    configured = [
        origin.strip().rstrip("/")
        for origin in FRONTEND_URL.split(",")
        if origin.strip()
    ]
    return list(dict.fromkeys(configured + _LOCAL_ORIGINS))


app = FastAPI(
    title="Talent Market Scout Agent API",
    version="1.0.0",
    description="LangGraph-powered Talent Market Intelligence & HITL Recruitment API.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_build_allowed_origins(),
    allow_origin_regex=r"^https://.*\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ScoutStartRequest(BaseModel):
    """Request payload to start a new market scouting run."""

    raw_request: str = Field(..., description="Natural-language hiring request.")
    user_id: str = Field(
        default="web_user",
        description="Stable user identifier for LangGraph Store preferences.",
    )
    explicit_currency: Optional[str] = Field(
        default=None,
        description="Optional 3-letter ISO currency code override.",
    )
    require_plan_approval: bool = Field(
        default=False,
        description="When True, pause after planning for HITL SearchPlan review.",
    )
    thread_id: Optional[str] = Field(
        default=None,
        description="Optional LangGraph thread UUID (auto-generated if omitted).",
    )

    @field_validator("raw_request")
    @classmethod
    def validate_raw_request(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("raw_request must not be empty.")
        return cleaned

    @field_validator("user_id")
    @classmethod
    def normalize_user_id(cls, value: str) -> str:
        return value.strip() or "web_user"

    @field_validator("explicit_currency")
    @classmethod
    def normalize_currency(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None


class ScoutResumeRequest(BaseModel):
    """Request payload to resume a paused LangGraph HITL interrupt."""

    thread_id: str = Field(..., description="Active LangGraph thread UUID.")
    resume_value: Any = Field(
        ...,
        description="Clarification text (Pause #1) or approval/edit dict (Pause #2).",
    )

    @field_validator("thread_id")
    @classmethod
    def validate_thread_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("thread_id must not be empty.")
        return cleaned


class ScoutRunResponse(BaseModel):
    """Normalized API response representing either an HITL pause or completed brief."""

    thread_id: str
    status: Literal["interrupted", "completed"]
    interrupt_payload: Optional[dict[str, Any]] = None
    market_brief_json: Optional[dict[str, Any]] = None
    market_brief_md: Optional[str] = None
    computed_metrics: Optional[dict[str, Any]] = None
    run_notes: list[str] = Field(default_factory=list)
    api_errors: list[str] = Field(default_factory=list)


def _build_run_response(
    thread_id: str,
    result: Any,
    snapshot: Any,
) -> ScoutRunResponse:
    """Construct a consistent ScoutRunResponse from graph output and state snapshot."""
    values = getattr(snapshot, "values", None) or {}
    state_data: dict[str, Any] = dict(values)
    if isinstance(result, dict):
        state_data.update(result)

    interrupts = getattr(snapshot, "interrupts", None) or ()
    if interrupts:
        raw_payload = interrupts[0].value
        payload_dict = (
            dict(raw_payload) if isinstance(raw_payload, dict) else {"value": raw_payload}
        )
        return ScoutRunResponse(
            thread_id=thread_id,
            status="interrupted",
            interrupt_payload=payload_dict,
            run_notes=list(state_data.get("run_notes") or []),
            api_errors=list(state_data.get("api_errors") or []),
        )

    return ScoutRunResponse(
        thread_id=thread_id,
        status="completed",
        market_brief_json=state_data.get("market_brief_json"),
        market_brief_md=state_data.get("market_brief_md"),
        computed_metrics=state_data.get("computed_metrics"),
        run_notes=list(state_data.get("run_notes") or []),
        api_errors=list(state_data.get("api_errors") or []),
    )


async def _invoke_and_build(
    thread_id: str,
    graph_input: Any,
    config: dict[str, Any],
) -> ScoutRunResponse:
    """Execute blocking LangGraph calls in a worker thread with safe HTTP error mapping."""
    try:
        result = await asyncio.to_thread(scout_graph.invoke, graph_input, config=config)
        snapshot = await asyncio.to_thread(scout_graph.get_state, config)
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Market scout execution failed ({type(exc).__name__}).",
        ) from exc

    return _build_run_response(thread_id=thread_id, result=result, snapshot=snapshot)


@app.get("/")
@app.get("/health")
async def health_check() -> dict[str, str]:
    """Lightweight health check for Render readiness and GitHub Actions keep-alive pings."""
    return {
        "status": "ok",
        "service": "talent-market-scout-agent",
        "primary_model": PRIMARY_LLM_MODEL,
        "fallback_model": FALLBACK_LLM_MODEL,
    }


@app.post("/api/scout/start", response_model=ScoutRunResponse)
async def start_scout_run(req: ScoutStartRequest) -> ScoutRunResponse:
    """Start a new Talent Market Scout graph execution for the given request."""
    thread_id = (req.thread_id or "").strip() or str(uuid.uuid4())
    config: dict[str, Any] = {
        "configurable": {"thread_id": thread_id},
        "max_concurrency": MAX_CONCURRENCY,
    }
    initial_state: dict[str, Any] = {
        "raw_request": req.raw_request,
        "user_id": req.user_id,
        "require_plan_approval": req.require_plan_approval,
    }
    if req.explicit_currency is not None:
        initial_state["explicit_currency"] = req.explicit_currency

    return await _invoke_and_build(
        thread_id=thread_id,
        graph_input=initial_state,
        config=config,
    )


@app.post("/api/scout/resume", response_model=ScoutRunResponse)
async def resume_scout_run(req: ScoutResumeRequest) -> ScoutRunResponse:
    """Resume an interrupted LangGraph thread using Command(resume=...)."""
    config: dict[str, Any] = {
        "configurable": {"thread_id": req.thread_id},
        "max_concurrency": MAX_CONCURRENCY,
    }
    snapshot = await asyncio.to_thread(scout_graph.get_state, config)
    interrupts = getattr(snapshot, "interrupts", None) or ()
    if not interrupts:
        if not getattr(snapshot, "values", None) and not getattr(snapshot, "next", None):
            raise HTTPException(status_code=404, detail=f"Unknown thread_id: {req.thread_id}")
        raise HTTPException(
            status_code=409,
            detail="Thread is not currently paused at an interrupt.",
        )

    return await _invoke_and_build(
        thread_id=req.thread_id,
        graph_input=Command(resume=req.resume_value),
        config=config,
    )
