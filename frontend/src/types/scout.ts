export type ConfidenceLevel = "High" | "Medium" | "Low";
export type OutlookLabel = "Favourable" | "Competitive" | "Hard to fill";
export type InsightDimension = "Demand & Volume" | "Compensation" | "Skills";

export interface HealthResponse {
  status: string;
  service: string;
  primary_model: string;
  fallback_model: string;
}

export interface SearchPlan {
  title_variants: string[];
  location_query: string;
  country_code: string;
  max_days_old: number;
  target_postings: number;
}

export interface ClarificationInterrupt {
  pause_type: "clarification";
  reason?: string | null;
  questions: string[];
}

export interface PlanApprovalInterrupt {
  pause_type: "plan_approval";
  search_plan: SearchPlan;
}

export type InterruptPayload = ClarificationInterrupt | PlanApprovalInterrupt;

export interface MarketInsight {
  dimension: InsightDimension;
  finding: string;
  confidence: ConfidenceLevel;
  posting_count: number;
  evidence_note: string;
}

export interface MarketRecommendations {
  suggested_job_title: string;
  recommended_salary_band: string;
  top_skills_to_lead_with: string[];
}

export interface HiringOutlook {
  label: OutlookLabel;
  one_line_reason: string;
}

export interface RunNotes {
  questions_asked: string[];
  answers_given?: string | null;
  postings_analyzed: number;
  retries_used: number;
  assumptions: string[];
}

export interface MarketBrief {
  role: string;
  location: string;
  currency: string;
  summary: string;
  insights: MarketInsight[];
  recommendations: MarketRecommendations;
  hiring_outlook: HiringOutlook;
  run_notes: RunNotes;
}

export interface RecencyBuckets {
  "0-7d": number;
  "8-14d": number;
  "15-30d": number;
  older_or_unknown: number;
  within_7_days_pct: number;
  within_30_days_pct: number;
}

export interface EmployerCount {
  company: string;
  count: number;
}

export interface CompensationMetrics {
  currency: string;
  total_postings: number;
  disclosed_count: number;
  disclosure_pct: number;
  median: number | null;
  p25: number | null;
  p75: number | null;
  min_salary: number | null;
  max_salary: number | null;
  assumptions: string[];
}

export interface SkillFrequency {
  skill: string;
  count: number;
  pct_of_postings: number;
}

export interface ConfidenceMap {
  demand: ConfidenceLevel;
  compensation: ConfidenceLevel;
  skills: ConfidenceLevel;
}

export interface ComputedMetrics {
  total_postings: number;
  providers_used: string[];
  demand: {
    total_postings: number;
    providers_used: string[];
    recency: RecencyBuckets;
    top_employers: EmployerCount[];
  };
  compensation: CompensationMetrics;
  skills: SkillFrequency[];
  confidence: ConfidenceMap;
}

export interface ScoutStartRequest {
  raw_request: string;
  user_id?: string;
  explicit_currency?: string | null;
  require_plan_approval?: boolean;
  thread_id?: string | null;
}

export type ResumePlanValue =
  | { approved: true }
  | {
      title_variants: string[];
      location_query: string;
      country_code: string;
      max_days_old: number;
      target_postings: number;
    };

export interface ScoutResumeRequest {
  thread_id: string;
  resume_value: string | ResumePlanValue;
}

export interface ScoutRunResponse {
  thread_id: string;
  status: "interrupted" | "completed";
  interrupt_payload: InterruptPayload | null;
  market_brief_json: MarketBrief | null;
  market_brief_md: string | null;
  computed_metrics: ComputedMetrics | null;
  run_notes: string[];
  api_errors: string[];
}
