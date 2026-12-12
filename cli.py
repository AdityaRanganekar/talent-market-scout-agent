"""Interactive CLI runner for the Talent Market Scout Agent."""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

from langgraph.types import Command

from src.config import MAX_CONCURRENCY
from src.graph.workflow import compile_scout_graph


def _parse_args() -> argparse.Namespace:
    """Parse CLI arguments for one-shot or interactive market scouting runs."""
    parser = argparse.ArgumentParser(
        description="Run the Joveo Talent Market Scout Agent from the command line."
    )
    parser.add_argument(
        "--request",
        type=str,
        default=None,
        help="Natural-language hiring request (prompted interactively if omitted).",
    )
    parser.add_argument(
        "--user-id",
        type=str,
        default="cli_user",
        help="Stable user identifier for LangGraph Store preferences.",
    )
    parser.add_argument(
        "--currency",
        type=str,
        default=None,
        help="Optional 3-letter reporting currency override (e.g., USD, INR, GBP).",
    )
    parser.add_argument(
        "--approve-plan",
        action="store_true",
        help="Pause after planning to review/edit SearchPlan before fetching jobs.",
    )
    parser.add_argument(
        "--thread-id",
        type=str,
        default=None,
        help="Optional LangGraph thread UUID (generated automatically if omitted).",
    )
    parser.add_argument(
        "--save-prefix",
        type=str,
        default=None,
        help="Optional output prefix to write <prefix>.json and <prefix>.md.",
    )
    return parser.parse_args()


def _prompt_interrupt_response(payload: Any) -> Any:
    """Render an HITL interrupt payload cleanly and read the user's resume input."""
    if not isinstance(payload, dict):
        print(f"\n[Action Required] {payload}")
        return input("Your response: ").strip()

    pause_type = payload.get("pause_type")
    if pause_type == "clarification":
        print("\n=== Clarification Needed ===")
        if payload.get("reason"):
            print(f"Reason: {payload['reason']}")
        questions = payload.get("questions") or []
        for idx, question in enumerate(questions, start=1):
            print(f"  {idx}. {question}")
        return input("\nYour answer(s): ").strip()

    if pause_type == "plan_approval":
        print("\n=== Search Plan Approval ===")
        print(json.dumps(payload.get("search_plan") or {}, indent=2))
        reply = input(
            "\nPress Enter or type 'approve' to run (or paste JSON overrides): "
        ).strip()
        if not reply or reply.lower() in {"approve", "approved", "yes", "y", "ok"}:
            return {"approved": True}
        return reply

    print(f"\n[Interrupt] {json.dumps(payload, indent=2)}")
    return input("Your response: ").strip()


def run_cli(args: argparse.Namespace) -> int:
    """Execute the scout graph end-to-end, handling any HITL interrupts."""
    raw_request = (args.request or "").strip()
    if not raw_request:
        raw_request = input("Enter hiring request (e.g., 'Data Analyst, Bangalore'): ").strip()
    if not raw_request:
        print("Error: hiring request cannot be empty.")
        return 1

    thread_id = args.thread_id or str(uuid.uuid4())
    graph = compile_scout_graph()
    config: dict[str, Any] = {
        "configurable": {"thread_id": thread_id},
        "max_concurrency": MAX_CONCURRENCY,
    }

    initial_state: dict[str, Any] = {
        "raw_request": raw_request,
        "user_id": args.user_id,
        "require_plan_approval": bool(args.approve_plan),
    }
    if args.currency:
        initial_state["explicit_currency"] = args.currency.strip().upper()

    result = graph.invoke(initial_state, config=config)

    while True:
        snapshot = graph.get_state(config)
        if not snapshot.interrupts:
            break
        payload = snapshot.interrupts[0].value
        resume_value = _prompt_interrupt_response(payload)
        result = graph.invoke(Command(resume=resume_value), config=config)

    brief_md = result.get("market_brief_md") or ""
    brief_json = result.get("market_brief_json") or {}

    print("\n" + brief_md)

    if args.save_prefix:
        prefix = Path(args.save_prefix)
        prefix.parent.mkdir(parents=True, exist_ok=True)
        json_path = Path(f"{args.save_prefix}.json")
        md_path = Path(f"{args.save_prefix}.md")
        json_path.write_text(json.dumps(brief_json, indent=2) + "\n", encoding="utf-8")
        md_path.write_text(brief_md, encoding="utf-8")
        print(f"Saved outputs to {json_path} and {md_path}")

    return 0


def main() -> None:
    """CLI entrypoint."""
    try:
        raise SystemExit(run_cli(_parse_args()))
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        raise SystemExit(130)


if __name__ == "__main__":
    main()
