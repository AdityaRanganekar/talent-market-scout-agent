"""Resilient Gemini LLM factory with structured-output retries and model fallback."""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

from src.config import FALLBACK_LLM_MODEL, PRIMARY_LLM_MODEL, get_google_api_key


def build_chat_model(model_name: str, temperature: float = 0.0) -> ChatGoogleGenerativeAI:
    """Instantiate a ChatGoogleGenerativeAI client with single-attempt SDK calls.

    Setting ``max_retries=1`` disables the SDK's default 6-attempt retry loop so
    LangChain's ``.with_retry(stop_after_attempt=2)`` and ``.with_fallbacks(...)``
    control retry and model-failover latency deterministically.
    """
    return ChatGoogleGenerativeAI(
        model=model_name,
        temperature=temperature,
        google_api_key=get_google_api_key(required=True),
        max_retries=1,
    )


def get_structured_llm(
    schema: type[BaseModel],
    temperature: float = 0.0,
) -> Runnable[Any, Any]:
    """Return a structured-output Gemini chain with retry and fallback model protection."""
    primary = build_chat_model(PRIMARY_LLM_MODEL, temperature=temperature)
    fallback = build_chat_model(FALLBACK_LLM_MODEL, temperature=temperature)
    return (
        primary.with_structured_output(schema)
        .with_retry(stop_after_attempt=2)
        .with_fallbacks([fallback.with_structured_output(schema)])
    )


def get_tool_bound_llm(
    tools: list[Any],
    temperature: float = 0.0,
) -> Runnable[Any, Any]:
    """Return a tool-bound Gemini chain with retry and fallback model protection."""
    primary = build_chat_model(PRIMARY_LLM_MODEL, temperature=temperature)
    fallback = build_chat_model(FALLBACK_LLM_MODEL, temperature=temperature)
    return (
        primary.bind_tools(tools)
        .with_retry(stop_after_attempt=2)
        .with_fallbacks([fallback.bind_tools(tools)])
    )
