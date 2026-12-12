"""Deterministic Markdown renderer for MarketBrief reports."""

from __future__ import annotations

from typing import Any

from src.schemas import MarketBrief


def _esc_pipe(text: str) -> str:
    """Escape Markdown table pipe delimiters and collapse newlines for table cells."""
    return " ".join(str(text).replace("|", "\\|").splitlines()).strip()


def render_market_brief_markdown(brief: MarketBrief | dict[str, Any]) -> str:
    """Deterministically render a validated MarketBrief into client-ready Markdown."""
    model = brief if isinstance(brief, MarketBrief) else MarketBrief.model_validate(brief)

    lines: list[str] = [
        f"# Talent Market Brief: {model.role} — {model.location}",
        "",
        (
            f"**Currency:** {model.currency} | "
            f"**Hiring Outlook:** {model.hiring_outlook.label} | "
            f"**Postings Analyzed:** {model.run_notes.postings_analyzed}"
        ),
        "",
        "## Executive Summary",
        "",
        model.summary.strip(),
        "",
        "## Market Insights",
        "",
        "| Dimension | Confidence | Postings | Finding | Evidence Note |",
        "| :--- | :--- | ---: | :--- | :--- |",
    ]

    for insight in model.insights:
        lines.append(
            f"| {_esc_pipe(insight.dimension)} "
            f"| {_esc_pipe(insight.confidence)} "
            f"| {insight.posting_count} "
            f"| {_esc_pipe(insight.finding)} "
            f"| {_esc_pipe(insight.evidence_note)} |"
        )

    rec = model.recommendations
    skills_str = ", ".join(rec.top_skills_to_lead_with) if rec.top_skills_to_lead_with else "None listed"
    lines.extend(
        [
            "",
            "## Recruiting Recommendations",
            "",
            f"- **Suggested Job Title:** {rec.suggested_job_title}",
            f"- **Recommended Salary Band:** {rec.recommended_salary_band}",
            f"- **Top Skills to Lead With:** {skills_str}",
            "",
            "## Hiring Outlook",
            "",
            f"**{model.hiring_outlook.label}** — {model.hiring_outlook.one_line_reason}",
            "",
            "## Run Notes & Methodology",
            "",
            f"- **Postings Analyzed:** {model.run_notes.postings_analyzed}",
            f"- **Retries Used:** {model.run_notes.retries_used}",
        ]
    )

    if model.run_notes.questions_asked:
        lines.append("- **Clarifying Questions Asked:**")
        for question in model.run_notes.questions_asked:
            lines.append(f"  - {question}")
    else:
        lines.append("- **Clarifying Questions Asked:** None")

    answers_text = model.run_notes.answers_given or "None"
    lines.append(f"- **Clarification Answers Given:** {answers_text}")

    if model.run_notes.assumptions:
        lines.append("- **Assumptions:**")
        for assumption in model.run_notes.assumptions:
            lines.append(f"  - {assumption}")
    else:
        lines.append("- **Assumptions:** None")

    return "\n".join(lines) + "\n"
