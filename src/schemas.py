"""Strict Pydantic v2 schemas for structured LLM I/O and market briefs."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class IntakeExtraction(BaseModel):
    """Initial structured parameters extracted from a user's hiring request."""

    role: str = Field(..., description="Target job title or role requested by the user.")
    location: str = Field(..., description="Target city, region, or country for hiring.")
    country_code: str = Field(
        default="us",
        description="Lowercase 2-letter Adzuna country code (e.g. 'us', 'in', 'gb').",
    )
    seniority: Optional[str] = Field(
        default=None,
        description="Optional seniority level such as Junior, Mid, Senior, Staff, or Lead.",
    )
    work_mode: Optional[str] = Field(
        default=None,
        description="Optional work arrangement such as Remote, Hybrid, or Onsite.",
    )
    explicit_currency: Optional[str] = Field(
        default=None,
        description="Explicit 3-letter ISO currency code requested by the user, if any.",
    )


class ClarityAssessment(BaseModel):
    """Gatekeeper schema determining whether the intake needs HITL clarification."""

    is_clear: bool = Field(
        ...,
        description="True if role and location/country are sufficiently specified to search.",
    )
    role: str = Field(..., description="Normalized or provisional target job title.")
    location: str = Field(..., description="Normalized or provisional target location.")
    country_code: str = Field(
        ...,
        description="Lowercase 2-letter Adzuna country code inferred from location.",
    )
    seniority: Optional[str] = Field(
        default=None,
        description="Extracted seniority level, if stated.",
    )
    work_mode: Optional[str] = Field(
        default=None,
        description="Extracted work mode, if stated.",
    )
    ambiguity_reason: Optional[str] = Field(
        default=None,
        description="Concise reason why clarification is needed when is_clear is False.",
    )
    questions: list[str] = Field(
        default_factory=list,
        description="1 to 3 concise clarifying questions when is_clear is False; empty otherwise.",
    )

    @model_validator(mode="after")
    def validate_questions_by_clarity(self) -> ClarityAssessment:
        """Enforce 1-3 non-empty questions when ambiguous and clear them when unambiguous."""
        cleaned = [q.strip() for q in self.questions if q and q.strip()]
        if self.is_clear:
            self.questions = []
            return self
        if not (1 <= len(cleaned) <= 3):
            raise ValueError(
                "ClarityAssessment requires between 1 and 3 non-empty questions when is_clear is False."
            )
        self.questions = cleaned
        return self


class ClarificationResolution(BaseModel):
    """Resolved search parameters after merging user answers to clarifying questions."""

    role: str = Field(..., description="Resolved target job title.")
    location: str = Field(..., description="Resolved target location.")
    country_code: str = Field(
        ...,
        description="Resolved lowercase 2-letter Adzuna country code.",
    )
    seniority: Optional[str] = Field(
        default=None,
        description="Resolved seniority level, if specified.",
    )
    work_mode: Optional[str] = Field(
        default=None,
        description="Resolved work mode, if specified.",
    )
    assumptions_applied: list[str] = Field(
        default_factory=list,
        description="Defaults or assumptions applied for any unanswered questions.",
    )


class SearchPlan(BaseModel):
    """Structured query plan used to fetch job postings from Adzuna."""

    title_variants: list[str] = Field(
        ...,
        min_length=1,
        max_length=3,
        description="1 to 3 job title query variants ordered from primary to broader.",
    )
    location_query: str = Field(
        ...,
        description="Location string passed to Adzuna's `where` query parameter.",
    )
    country_code: str = Field(
        ...,
        description="Lowercase 2-letter Adzuna country path segment.",
    )
    max_days_old: int = Field(
        default=30,
        ge=1,
        description="Maximum posting age window in days.",
    )
    target_postings: int = Field(
        default=60,
        ge=1,
        description="Target number of deduplicated postings to collect.",
    )


class PostingSkills(BaseModel):
    """Canonical technical/domain skills extracted from a single job posting."""

    posting_id: str = Field(..., description="Unique posting identifier from Adzuna.")
    skills: list[str] = Field(
        default_factory=list,
        description="List of distinct skill names grounded in this posting's text.",
    )


class BatchSkillExtraction(BaseModel):
    """Structured batch output mapping each posting_id to its extracted skills."""

    items: list[PostingSkills] = Field(
        default_factory=list,
        description="Per-posting extracted skills for the current batch.",
    )


class MarketInsight(BaseModel):
    """Single evidence-backed analytical insight inside the final market brief."""

    dimension: Literal["Demand & Volume", "Compensation", "Skills"] = Field(
        ...,
        description="Analytical pillar covered by this insight.",
    )
    finding: str = Field(
        ...,
        description="Concise factual takeaway grounded strictly in computed metrics.",
    )
    confidence: Literal["High", "Medium", "Low"] = Field(
        ...,
        description="Deterministic confidence rating derived from sample coverage.",
    )
    posting_count: int = Field(
        ...,
        ge=0,
        description="Number of postings supporting this insight.",
    )
    evidence_note: str = Field(
        ...,
        description="Specific metric/coverage note backing the finding and confidence.",
    )


class MarketRecommendations(BaseModel):
    """Actionable recruiting recommendations derived from market evidence."""

    suggested_job_title: str = Field(
        ...,
        description="Recommended primary job title for requisition launch.",
    )
    recommended_salary_band: str = Field(
        ...,
        description="Recommended compensation range in the resolved target currency.",
    )
    top_skills_to_lead_with: list[str] = Field(
        ...,
        description="Highest-signal skills to highlight at the top of the JD.",
    )


class HiringOutlook(BaseModel):
    """Summary hiring difficulty classification and rationale."""

    label: Literal["Favourable", "Competitive", "Hard to fill"] = Field(
        ...,
        description="Overall hiring market difficulty classification.",
    )
    one_line_reason: str = Field(
        ...,
        description="Single-sentence explanation tied to demand, salary, and skill signals.",
    )


class RunNotes(BaseModel):
    """Execution transparency and audit metadata attached to the market brief."""

    questions_asked: list[str] = Field(
        default_factory=list,
        description="Clarifying questions asked during HITL intake, if any.",
    )
    answers_given: Optional[str] = Field(
        default=None,
        description="User-provided clarification response, if any.",
    )
    postings_analyzed: int = Field(
        default=0,
        ge=0,
        description="Total deduplicated postings analyzed by deterministic metrics.",
    )
    retries_used: int = Field(
        default=0,
        ge=0,
        description="Number of query-broadening retries executed.",
    )
    assumptions: list[str] = Field(
        default_factory=list,
        description="Assumptions applied across intake, FX conversion, or retries.",
    )


class MarketBrief(BaseModel):
    """Complete structured talent market brief returned by the agent."""

    role: str = Field(..., description="Target role analyzed.")
    location: str = Field(..., description="Target location analyzed.")
    currency: str = Field(..., description="3-letter reporting currency code.")
    summary: str = Field(..., description="Executive summary of the talent market.")
    insights: list[MarketInsight] = Field(
        ...,
        description="Structured findings across Demand & Volume, Compensation, and Skills.",
    )
    recommendations: MarketRecommendations = Field(
        ...,
        description="Actionable hiring recommendations grounded in deterministic analytics.",
    )
    hiring_outlook: HiringOutlook = Field(
        ...,
        description="Market outlook label and one-line rationale.",
    )
    run_notes: RunNotes = Field(
        ...,
        description="Transparency notes covering HITL clarifications, sample size, and retries.",
    )
