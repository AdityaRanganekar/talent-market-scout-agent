import { useState } from "react";
import { ChevronDown, Download } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type {
  ComputedMetrics,
  ConfidenceLevel,
  MarketBrief,
  OutlookLabel,
} from "../types/scout";

interface MarketBriefViewProps {
  threadId: string;
  brief: MarketBrief;
  markdown: string;
  metrics: ComputedMetrics | null;
  runNotes: string[];
  apiErrors: string[];
  onReset: () => void;
}

function getBadgeStyle(level: ConfidenceLevel | OutlookLabel) {
  if (level === "High" || level === "Favourable") {
    return {
      color: "var(--pos-text)",
      backgroundColor: "var(--pos-bg)",
      borderColor: "var(--pos-border)",
    };
  }
  if (level === "Medium" || level === "Competitive") {
    return {
      color: "var(--warn-text)",
      backgroundColor: "var(--warn-bg)",
      borderColor: "var(--warn-border)",
    };
  }
  return {
    color: "var(--danger-text)",
    backgroundColor: "var(--danger-bg)",
    borderColor: "var(--danger-border)",
  };
}

function formatNumber(val: number | null | undefined, currency: string): string {
  if (val === null || val === undefined) return "N/A";
  const locale = currency.trim().toUpperCase() === "INR" ? "en-IN" : "en-US";
  return Math.round(val).toLocaleString(locale);
}

function triggerDownload(content: string, filename: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export function MarketBriefView({
  threadId,
  brief,
  markdown,
  metrics,
  runNotes,
  apiErrors,
  onReset,
}: MarketBriefViewProps) {
  const [activeTab, setActiveTab] = useState<"structured" | "markdown">("structured");

  const slug = `${brief.role}-${brief.location}`
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");

  const providers = metrics?.providers_used?.length ? metrics.providers_used.join(", ") : "N/A";
  const comp = metrics?.compensation;
  const topEmployers = metrics?.demand?.top_employers?.slice(0, 4) ?? [];
  const topSkills = metrics?.skills?.slice(0, 10) ?? [];
  const maxSkillCount = topSkills.length > 0 ? Math.max(...topSkills.map((s) => s.count)) : 1;

  const combinedAssumptions = Array.from(
    new Set([...(brief.run_notes?.assumptions ?? []), ...(runNotes ?? [])]),
  );

  return (
    <div className="space-y-5">
      {/* Header & Action Bar */}
      <div className="tms-card rounded-xl p-6 sm:p-7 space-y-4">
        <div className="space-y-1.5">
          <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-[var(--ink-primary)]">
            {brief.role} — {brief.location}
          </h1>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--ink-muted)] font-mono tabular-nums">
            <span>Currency: {brief.currency}</span>
            <span>/</span>
            <span>Postings: {brief.run_notes.postings_analyzed}</span>
            <span>/</span>
            <span>Providers: {providers}</span>
            <span>/</span>
            <span>Thread: {threadId.slice(0, 8)}</span>
          </div>
        </div>

        {/* Hiring Outlook Callout Row */}
        <div
          className="flex flex-col sm:flex-row sm:items-center gap-2.5 rounded-lg border px-4 py-3"
          style={{
            backgroundColor: "var(--bg-subtle)",
            borderColor: "var(--border-hairline)",
          }}
        >
          <span
            className="inline-flex w-fit shrink-0 items-center rounded-md border px-2.5 py-0.5 text-xs font-semibold"
            style={getBadgeStyle(brief.hiring_outlook.label)}
          >
            {brief.hiring_outlook.label}
          </span>
          <p className="text-xs sm:text-sm text-[var(--ink-secondary)] leading-relaxed">
            {brief.hiring_outlook.one_line_reason}
          </p>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-hairline)] pt-4">
          {/* Apple-style Segmented View Switcher */}
          <div
            className="inline-flex rounded-lg border border-[var(--border-hairline)] p-0.5"
            style={{ backgroundColor: "var(--bg-subtle)" }}
          >
            <button
              type="button"
              onClick={() => setActiveTab("structured")}
              className="rounded-md px-3 py-1.5 text-xs font-medium transition-colors"
              style={
                activeTab === "structured"
                  ? {
                      backgroundColor: "var(--bg-surface)",
                      color: "var(--ink-primary)",
                      border: "1px solid var(--border-hairline)",
                      boxShadow: "var(--card-shadow)",
                    }
                  : {
                      backgroundColor: "transparent",
                      color: "var(--ink-secondary)",
                      border: "1px solid transparent",
                    }
              }
            >
              Structured Brief
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("markdown")}
              className="rounded-md px-3 py-1.5 text-xs font-medium transition-colors"
              style={
                activeTab === "markdown"
                  ? {
                      backgroundColor: "var(--bg-surface)",
                      color: "var(--ink-primary)",
                      border: "1px solid var(--border-hairline)",
                      boxShadow: "var(--card-shadow)",
                    }
                  : {
                      backgroundColor: "transparent",
                      color: "var(--ink-secondary)",
                      border: "1px solid transparent",
                    }
              }
            >
              Markdown Source
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() =>
                triggerDownload(markdown, `${slug || "market-brief"}.md`, "text/markdown")
              }
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:border-[var(--border-strong)] transition-colors"
            >
              <Download size={13} strokeWidth={1.5} />
              Download .md
            </button>
            <button
              type="button"
              onClick={() =>
                triggerDownload(
                  JSON.stringify(brief, null, 2) + "\n",
                  `${slug || "market-brief"}.json`,
                  "application/json",
                )
              }
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:border-[var(--border-strong)] transition-colors"
            >
              <Download size={13} strokeWidth={1.5} />
              Download .json
            </button>
            <button
              type="button"
              onClick={onReset}
              className="tms-cta rounded-lg px-3.5 py-1.5 text-xs font-medium"
            >
              New Analysis
            </button>
          </div>
        </div>
      </div>

      {activeTab === "structured" ? (
        <div className="space-y-5">
          {/* Executive Summary */}
          <section className="tms-card rounded-xl p-6 space-y-2">
            <h2 className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
              Executive Summary
            </h2>
            <p className="text-sm sm:text-[15px] leading-relaxed text-[var(--ink-primary)]">
              {brief.summary}
            </p>
          </section>

          {/* Key Metrics Strip */}
          {metrics ? (
            <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="tms-card rounded-xl p-5 space-y-1.5">
                <p className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                  Sample &amp; Freshness
                </p>
                <p className="text-2xl font-semibold font-mono tabular-nums text-[var(--ink-primary)]">
                  {metrics.total_postings} postings
                </p>
                <p className="text-xs font-mono tabular-nums text-[var(--ink-secondary)]">
                  {metrics.demand.recency.within_7_days_pct}% within 7d /{" "}
                  {metrics.demand.recency.within_30_days_pct}% within 30d
                </p>
              </div>

              <div className="tms-card rounded-xl p-5 space-y-1.5">
                <p className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                  Annualized Compensation
                </p>
                {comp && comp.disclosed_count > 0 && comp.median !== null ? (
                  <>
                    <p className="text-2xl font-semibold font-mono tabular-nums text-[var(--ink-primary)]">
                      {comp.currency} {formatNumber(comp.median, comp.currency)}
                    </p>
                    <p className="text-xs font-mono tabular-nums text-[var(--ink-secondary)]">
                      P25–P75: {formatNumber(comp.p25, comp.currency)}–
                      {formatNumber(comp.p75, comp.currency)} ({comp.disclosure_pct}% disclosed)
                    </p>
                  </>
                ) : (
                  <>
                    <p className="text-2xl font-semibold font-mono tabular-nums text-[var(--ink-primary)]">
                      Undisclosed
                    </p>
                    <p className="text-xs font-mono tabular-nums text-[var(--ink-secondary)]">
                      0% salary disclosure across sample
                    </p>
                  </>
                )}
              </div>

              <div className="tms-card rounded-xl p-5 space-y-2">
                <p className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                  Top Employers
                </p>
                {topEmployers.length > 0 ? (
                  <ul className="space-y-1 text-xs">
                    {topEmployers.map((emp) => (
                      <li key={emp.company} className="flex items-center justify-between gap-2">
                        <span className="truncate text-[var(--ink-primary)]">{emp.company}</span>
                        <span className="font-mono tabular-nums text-[var(--ink-secondary)]">
                          {emp.count}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-[var(--ink-secondary)]">
                    No named employers disclosed.
                  </p>
                )}
              </div>
            </section>
          ) : null}

          {/* Market Insights (3 Pillars) */}
          <section className="tms-card rounded-xl p-6 space-y-4">
            <h2 className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
              Market Insights
            </h2>
            <div className="divide-y divide-[var(--border-hairline)]">
              {brief.insights.map((insight) => (
                <div key={insight.dimension} className="py-4 first:pt-0 last:pb-0 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-[var(--ink-primary)]">
                      {insight.dimension}
                    </span>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono tabular-nums text-[var(--ink-muted)]">
                        n={insight.posting_count}
                      </span>
                      <span
                        className="rounded-md border px-2 py-0.5 text-xs font-medium"
                        style={getBadgeStyle(insight.confidence)}
                      >
                        {insight.confidence} Confidence
                      </span>
                    </div>
                  </div>
                  <p className="text-sm text-[var(--ink-primary)] leading-relaxed">
                    {insight.finding}
                  </p>
                  <p className="text-xs text-[var(--ink-secondary)]">{insight.evidence_note}</p>
                </div>
              ))}
            </div>
          </section>

          {/* Top Skills Demand + Recruiting Recommendations */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <section className="tms-card rounded-xl p-6 space-y-4">
              <h2 className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                Top Skills Demand
              </h2>
              {topSkills.length > 0 ? (
                <div className="space-y-3">
                  {topSkills.map((item) => {
                    const widthPct = Math.max(4, Math.round((item.count / maxSkillCount) * 100));
                    return (
                      <div key={item.skill} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-medium text-[var(--ink-primary)]">
                            {item.skill}
                          </span>
                          <span className="font-mono tabular-nums text-[var(--ink-secondary)]">
                            {item.count} ({item.pct_of_postings}%)
                          </span>
                        </div>
                        <div className="h-1.5 w-full rounded-full bg-[var(--bg-subtle)] overflow-hidden">
                          <div
                            className="h-full rounded-full"
                            style={{
                              width: `${widthPct}%`,
                              backgroundColor: "var(--accent-data)",
                            }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <p className="text-xs text-[var(--ink-secondary)]">
                  Insufficient skill occurrences extracted across fetched postings.
                </p>
              )}
            </section>

            <section className="tms-card rounded-xl p-6 space-y-4">
              <h2 className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                Recruiting Recommendations
              </h2>
              <div className="space-y-3 text-sm">
                <div>
                  <span className="block text-xs text-[var(--ink-muted)]">
                    Suggested Job Title
                  </span>
                  <span className="font-medium text-[var(--ink-primary)]">
                    {brief.recommendations.suggested_job_title}
                  </span>
                </div>
                <div>
                  <span className="block text-xs text-[var(--ink-muted)]">
                    Recommended Salary Band
                  </span>
                  <span className="font-medium font-mono tabular-nums text-[var(--ink-primary)]">
                    {brief.recommendations.recommended_salary_band}
                  </span>
                </div>
                <div>
                  <span className="block text-xs text-[var(--ink-muted)] mb-1.5">
                    Top Skills to Lead With
                  </span>
                  {brief.recommendations.top_skills_to_lead_with.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {brief.recommendations.top_skills_to_lead_with.map((skill) => (
                        <span
                          key={skill}
                          className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--ink-primary)]"
                        >
                          {skill}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <span className="text-xs text-[var(--ink-secondary)]">None specified</span>
                  )}
                </div>
              </div>
            </section>
          </div>
        </div>
      ) : (
        <section className="tms-card rounded-xl p-6 sm:p-8 tms-markdown overflow-x-auto">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{markdown}</ReactMarkdown>
        </section>
      )}

      {/* Collapsible Run Notes & Methodology Drawer */}
      <details className="tms-card rounded-xl">
        <summary className="flex cursor-pointer items-center justify-between px-6 py-4 text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)] select-none">
          <span>Run Notes &amp; Methodology</span>
          <ChevronDown size={15} strokeWidth={1.5} />
        </summary>
        <div className="border-t border-[var(--border-hairline)] px-6 py-4 space-y-3 text-xs text-[var(--ink-secondary)]">
          <div className="flex flex-wrap gap-4 font-mono tabular-nums">
            <span>postings_analyzed: {brief.run_notes.postings_analyzed}</span>
            <span>retries_used: {brief.run_notes.retries_used}</span>
          </div>
          {brief.run_notes.questions_asked.length > 0 ? (
            <div>
              <span className="font-medium text-[var(--ink-primary)]">
                Clarifying Questions Asked:
              </span>
              <ul className="mt-1 list-disc pl-5 space-y-0.5">
                {brief.run_notes.questions_asked.map((q, idx) => (
                  <li key={idx}>{q}</li>
                ))}
              </ul>
              <p className="mt-1">
                <span className="font-medium text-[var(--ink-primary)]">Answers Given:</span>{" "}
                {brief.run_notes.answers_given || "None"}
              </p>
            </div>
          ) : null}
          {combinedAssumptions.length > 0 ? (
            <div>
              <span className="font-medium text-[var(--ink-primary)]">Assumptions &amp; Log:</span>
              <ul className="mt-1 list-disc pl-5 space-y-0.5">
                {combinedAssumptions.map((note, idx) => (
                  <li key={idx}>{note}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {apiErrors.length > 0 ? (
            <div>
              <span className="font-medium" style={{ color: "var(--danger-text)" }}>
                API Warnings / Failover Notes:
              </span>
              <ul className="mt-1 list-disc pl-5 space-y-0.5">
                {apiErrors.map((err, idx) => (
                  <li key={idx}>{err}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      </details>
    </div>
  );
}
