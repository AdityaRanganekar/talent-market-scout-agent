"""Generate and audit official Deliverable #2 sample runs against the live Render API."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.schemas import MarketBrief  # noqa: E402

DEFAULT_API_URL = "https://talent-market-scout-api.onrender.com"
SAMPLES_DIR = ROOT_DIR / "samples"


def _parse_args() -> argparse.Namespace:
    """Parse CLI options for live sample generation."""
    parser = argparse.ArgumentParser(
        description="Run clear and ambiguous sample queries against the live Render API."
    )
    parser.add_argument(
        "--api-url",
        type=str,
        default=DEFAULT_API_URL,
        help=f"Base URL of the deployed FastAPI backend (default: {DEFAULT_API_URL}).",
    )
    return parser.parse_args()


def _preflight_health(client: httpx.Client, api_url: str) -> dict[str, Any]:
    """Verify /health returns 200 OK with status='ok', tolerating initial cold start."""
    last_error: str | None = None
    for attempt in range(3):
        try:
            resp = client.get(f"{api_url}/health")
            if resp.status_code == 200:
                data = resp.json()
                assert data.get("status") == "ok", f"Unexpected /health status: {data}"
                return data
            last_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
        except httpx.RequestError as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        if attempt < 2:
            time.sleep(3.0)
    raise RuntimeError(f"Pre-flight health check failed at {api_url}/health: {last_error}")


def _audit_sample(label: str, resp: dict[str, Any]) -> MarketBrief:
    """Validate MarketBrief schema, deterministic metric parity, and Markdown alignment."""
    brief_raw = resp.get("market_brief_json")
    brief_md = resp.get("market_brief_md") or ""
    metrics = resp.get("computed_metrics")

    assert isinstance(brief_raw, dict) and brief_raw, f"[{label}] Missing market_brief_json"
    assert isinstance(brief_md, str) and brief_md.strip(), f"[{label}] Empty market_brief_md"
    assert isinstance(metrics, dict) and metrics, f"[{label}] Missing computed_metrics"

    brief = MarketBrief.model_validate(brief_raw)

    total_postings = int(metrics["total_postings"])
    providers_used = metrics.get("providers_used") or []
    assert total_postings > 0, f"[{label}] Expected >0 live postings, got {total_postings}"
    assert providers_used, f"[{label}] Expected non-empty providers_used"
    assert (
        brief.run_notes.postings_analyzed == total_postings
    ), f"[{label}] postings_analyzed ({brief.run_notes.postings_analyzed}) != total_postings ({total_postings})"

    comp = metrics["compensation"]
    conf = metrics["confidence"]
    disclosed_count = int(comp["disclosed_count"])

    expected_dimensions = {
        "Demand & Volume": (total_postings, conf["demand"]),
        "Compensation": (disclosed_count, conf["compensation"]),
        "Skills": (total_postings, conf["skills"]),
    }
    seen_dimensions = {insight.dimension for insight in brief.insights}
    assert seen_dimensions == set(
        expected_dimensions.keys()
    ), f"[{label}] Missing insight dimensions: {seen_dimensions}"

    for insight in brief.insights:
        exp_count, exp_conf = expected_dimensions[insight.dimension]
        assert insight.posting_count == exp_count, (
            f"[{label}] {insight.dimension} posting_count={insight.posting_count} != {exp_count}"
        )
        assert insight.confidence == exp_conf, (
            f"[{label}] {insight.dimension} confidence={insight.confidence} != {exp_conf}"
        )

    band_lower = brief.recommendations.recommended_salary_band.lower()
    if disclosed_count == 0:
        assert (
            "undisclosed" in band_lower or "insufficient" in band_lower
        ), f"[{label}] Expected undisclosed salary band when disclosed_count==0, got: {brief.recommendations.recommended_salary_band}"
    else:
        assert comp["median"] is not None, f"[{label}] Expected median salary when disclosed_count={disclosed_count}"

    for token in (
        brief.role,
        brief.location,
        brief.currency,
        str(brief.run_notes.postings_analyzed),
    ):
        assert token in brief_md, f"[{label}] Expected '{token}' in market_brief_md"

    print(
        f"[AUDIT PASS] {label}: thread={resp.get('thread_id')} | "
        f"role={brief.role} | location={brief.location} | currency={brief.currency} | "
        f"postings={total_postings} | disclosed={disclosed_count} | median={comp['median']} | "
        f"providers={providers_used} | confidence={conf} | outlook={brief.hiring_outlook.label}"
    )
    return brief


def _write_sample(stem: str, brief: MarketBrief, markdown: str) -> tuple[Path, Path]:
    """Write validated JSON and Markdown outputs cleanly under samples/."""
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    json_path = SAMPLES_DIR / f"{stem}.json"
    md_path = SAMPLES_DIR / f"{stem}.md"

    json_path.write_text(
        json.dumps(brief.model_dump(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    md_text = markdown if markdown.endswith("\n") else markdown + "\n"
    md_path.write_text(md_text, encoding="utf-8")
    return json_path, md_path


def run_generation(api_url: str) -> int:
    """Execute both live sample runs, audit traceability, and save artifacts."""
    base_url = api_url.strip().rstrip("/")
    with httpx.Client(timeout=120.0) as client:
        health = _preflight_health(client, base_url)
        print(f"[PREFLIGHT] {base_url}/health -> {health}")

        # Run 1: Clear request (zero pauses)
        r_clear = client.post(
            f"{base_url}/api/scout/start",
            json={
                "raw_request": "Data Analyst, Bangalore",
                "user_id": "sample_runner_clear",
                "require_plan_approval": False,
            },
        )
        assert r_clear.status_code == 200, f"Clear run failed: {r_clear.status_code} {r_clear.text}"
        clear_data = r_clear.json()
        assert clear_data.get("status") == "completed", f"Expected completed status, got {clear_data}"
        assert (
            clear_data["market_brief_json"]["run_notes"]["questions_asked"] == []
        ), "Clear run should have questions_asked == []"

        clear_brief = _audit_sample("clear_run_data_analyst_bangalore", clear_data)
        c_json, c_md = _write_sample(
            "clear_run_data_analyst_bangalore",
            clear_brief,
            clear_data["market_brief_md"],
        )
        print(f"[SAVED] {c_json.relative_to(ROOT_DIR)} & {c_md.relative_to(ROOT_DIR)}")

        # Run 2: Ambiguous request -> HITL Pause #1 -> Command(resume=...)
        r_ambig_start = client.post(
            f"{base_url}/api/scout/start",
            json={
                "raw_request": "Engineer, Texas",
                "user_id": "sample_runner_ambiguous",
                "require_plan_approval": False,
            },
        )
        assert (
            r_ambig_start.status_code == 200
        ), f"Ambiguous start failed: {r_ambig_start.status_code} {r_ambig_start.text}"
        ambig_pause = r_ambig_start.json()
        assert ambig_pause.get("status") == "interrupted", f"Expected interrupted, got {ambig_pause}"
        pause_payload = ambig_pause.get("interrupt_payload") or {}
        assert (
            pause_payload.get("pause_type") == "clarification"
        ), f"Expected clarification pause, got {pause_payload}"
        questions = pause_payload.get("questions") or []
        assert len(questions) >= 1, f"Expected >=1 clarifying questions, got {questions}"
        thread_id = ambig_pause["thread_id"]
        print(f"[HITL PAUSE #1] thread={thread_id} questions={questions}")

        r_ambig_resume = client.post(
            f"{base_url}/api/scout/resume",
            json={
                "thread_id": thread_id,
                "resume_value": "Software Engineer in Austin, Texas",
            },
        )
        assert (
            r_ambig_resume.status_code == 200
        ), f"Ambiguous resume failed: {r_ambig_resume.status_code} {r_ambig_resume.text}"
        ambig_done = r_ambig_resume.json()
        assert ambig_done.get("status") == "completed", f"Expected completed after resume, got {ambig_done}"
        assert ambig_done.get("thread_id") == thread_id
        run_notes = ambig_done["market_brief_json"]["run_notes"]
        assert len(run_notes.get("questions_asked") or []) >= 1
        assert bool(run_notes.get("answers_given"))

        ambig_brief = _audit_sample("ambiguous_run_engineer_texas", ambig_done)
        a_json, a_md = _write_sample(
            "ambiguous_run_engineer_texas",
            ambig_brief,
            ambig_done["market_brief_md"],
        )
        print(f"[SAVED] {a_json.relative_to(ROOT_DIR)} & {a_md.relative_to(ROOT_DIR)}")

    return 0


def main() -> None:
    """CLI entrypoint."""
    args = _parse_args()
    raise SystemExit(run_generation(args.api_url))


if __name__ == "__main__":
    main()
