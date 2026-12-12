import { useMemo, useState, type FormEvent } from "react";
import { Plus, X } from "lucide-react";
import type { PlanApprovalInterrupt, ResumePlanValue } from "../types/scout";

interface PlanApprovalCardProps {
  threadId: string;
  interrupt: PlanApprovalInterrupt;
  isLoading: boolean;
  onApprove: (value: ResumePlanValue) => void;
  onStartOver: () => void;
}

export function PlanApprovalCard({
  threadId,
  interrupt,
  isLoading,
  onApprove,
  onStartOver,
}: PlanApprovalCardProps) {
  const initialPlan = interrupt.search_plan;

  const [titleVariants, setTitleVariants] = useState<string[]>(
    initialPlan.title_variants.length > 0 ? [...initialPlan.title_variants] : [""],
  );
  const [locationQuery, setLocationQuery] = useState(initialPlan.location_query ?? "");
  const [countryCode, setCountryCode] = useState(initialPlan.country_code ?? "us");
  const [maxDaysOld, setMaxDaysOld] = useState(String(initialPlan.max_days_old ?? 30));
  const [targetPostings, setTargetPostings] = useState(String(initialPlan.target_postings ?? 60));

  const validation = useMemo(() => {
    const errors: string[] = [];
    const cleanedVariants = titleVariants.map((v) => v.trim()).filter((v) => v.length > 0);
    if (cleanedVariants.length < 1 || cleanedVariants.length > 3) {
      errors.push("Provide between 1 and 3 non-empty title variants.");
    }

    const cleanedCountry = countryCode.trim().toLowerCase();
    if (!/^[a-z]{2}$/.test(cleanedCountry)) {
      errors.push("Country code must be a 2-letter ISO code (e.g., us, in, gb).");
    }

    const parsedDays = Number(maxDaysOld);
    if (!Number.isInteger(parsedDays) || parsedDays < 1) {
      errors.push("Max posting age must be a whole number >= 1.");
    }

    const parsedTarget = Number(targetPostings);
    if (!Number.isInteger(parsedTarget) || parsedTarget < 1) {
      errors.push("Target postings must be a whole number >= 1.");
    }

    return {
      isValid: errors.length === 0,
      errors,
      cleanedVariants,
      cleanedLocation: locationQuery.trim(),
      cleanedCountry,
      parsedDays,
      parsedTarget,
    };
  }, [titleVariants, locationQuery, countryCode, maxDaysOld, targetPostings]);

  const isEdited = useMemo(() => {
    if (!validation.isValid) return true;
    const origVariants = initialPlan.title_variants.map((v) => v.trim());
    const sameVariants =
      origVariants.length === validation.cleanedVariants.length &&
      origVariants.every((v, idx) => v === validation.cleanedVariants[idx]);
    return !(
      sameVariants &&
      (initialPlan.location_query ?? "").trim() === validation.cleanedLocation &&
      (initialPlan.country_code ?? "").trim().toLowerCase() === validation.cleanedCountry &&
      initialPlan.max_days_old === validation.parsedDays &&
      initialPlan.target_postings === validation.parsedTarget
    );
  }, [initialPlan, validation]);

  const handleVariantChange = (idx: number, val: string) => {
    setTitleVariants((prev) => prev.map((item, i) => (i === idx ? val : item)));
  };

  const handleAddVariant = () => {
    if (titleVariants.length < 3) {
      setTitleVariants((prev) => [...prev, ""]);
    }
  };

  const handleRemoveVariant = (idx: number) => {
    setTitleVariants((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!validation.isValid || isLoading) return;
    if (!isEdited) {
      onApprove({ approved: true });
      return;
    }
    onApprove({
      title_variants: validation.cleanedVariants,
      location_query: validation.cleanedLocation,
      country_code: validation.cleanedCountry,
      max_days_old: validation.parsedDays,
      target_postings: validation.parsedTarget,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="tms-card rounded-xl p-6 sm:p-8 space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-hairline)] pb-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-[var(--ink-primary)]">
            Review Search Plan
          </h2>
          <p className="mt-1 text-sm text-[var(--ink-secondary)]">
            Approve or refine the query parameters before fetching live postings.
          </p>
        </div>
        <span className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-1 text-xs font-mono tabular-nums text-[var(--ink-muted)]">
          thread: {threadId.slice(0, 8)}
        </span>
      </div>

      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
            Title Variants (1 to 3)
          </span>
          {titleVariants.length < 3 ? (
            <button
              type="button"
              disabled={isLoading}
              onClick={handleAddVariant}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--ink-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--ink-primary)] transition-colors disabled:opacity-50"
            >
              <Plus size={13} strokeWidth={1.5} />
              Add variant
            </button>
          ) : null}
        </div>

        <div className="space-y-2">
          {titleVariants.map((variant, idx) => (
            <div key={idx} className="flex items-center gap-2">
              <input
                type="text"
                value={variant}
                onChange={(e) => handleVariantChange(idx, e.target.value)}
                disabled={isLoading}
                placeholder={`Title variant ${idx + 1}`}
                className="tms-input flex-1 rounded-lg px-3.5 py-2 text-sm disabled:opacity-60"
              />
              {titleVariants.length > 1 ? (
                <button
                  type="button"
                  disabled={isLoading}
                  aria-label={`Remove title variant ${idx + 1}`}
                  onClick={() => handleRemoveVariant(idx)}
                  className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-2 text-[var(--ink-muted)] hover:border-[var(--danger-border)] hover:text-[var(--danger-text)] transition-colors disabled:opacity-50"
                >
                  <X size={15} strokeWidth={1.5} />
                </button>
              ) : null}
            </div>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div className="space-y-1.5">
          <label
            htmlFor="plan-location"
            className="block text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]"
          >
            Location Query
          </label>
          <input
            id="plan-location"
            type="text"
            value={locationQuery}
            onChange={(e) => setLocationQuery(e.target.value)}
            disabled={isLoading}
            placeholder="Leave blank for country-wide"
            className="tms-input w-full rounded-lg px-3.5 py-2 text-sm disabled:opacity-60"
          />
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="plan-country"
            className="block text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]"
          >
            Country Code (ISO-2)
          </label>
          <input
            id="plan-country"
            type="text"
            maxLength={2}
            value={countryCode}
            onChange={(e) => setCountryCode(e.target.value.toLowerCase())}
            disabled={isLoading}
            placeholder="us"
            className="tms-input w-full rounded-lg px-3.5 py-2 text-sm font-mono lowercase disabled:opacity-60"
          />
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="plan-days"
            className="block text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]"
          >
            Max Posting Age (days)
          </label>
          <input
            id="plan-days"
            type="number"
            min={1}
            step={1}
            value={maxDaysOld}
            onChange={(e) => setMaxDaysOld(e.target.value)}
            disabled={isLoading}
            className="tms-input w-full rounded-lg px-3.5 py-2 text-sm font-mono tabular-nums disabled:opacity-60"
          />
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="plan-target"
            className="block text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]"
          >
            Target Postings
          </label>
          <input
            id="plan-target"
            type="number"
            min={1}
            step={1}
            value={targetPostings}
            onChange={(e) => setTargetPostings(e.target.value)}
            disabled={isLoading}
            className="tms-input w-full rounded-lg px-3.5 py-2 text-sm font-mono tabular-nums disabled:opacity-60"
          />
        </div>
      </div>

      {!validation.isValid ? (
        <div
          role="alert"
          className="rounded-lg border px-3.5 py-2.5 text-xs space-y-1"
          style={{
            borderColor: "var(--danger-border)",
            backgroundColor: "var(--danger-bg)",
            color: "var(--danger-text)",
          }}
        >
          {validation.errors.map((errMsg, idx) => (
            <p key={idx}>{errMsg}</p>
          ))}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <button
          type="button"
          disabled={isLoading}
          onClick={onStartOver}
          className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-4 py-2 text-sm font-medium text-[var(--ink-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--ink-primary)] transition-colors disabled:opacity-50"
        >
          Start Over
        </button>
        <button
          type="submit"
          disabled={!validation.isValid || isLoading}
          className="tms-cta rounded-lg px-5 py-2.5 text-sm font-medium"
        >
          {isLoading ? "Fetching & analyzing postings..." : "Approve & Fetch Postings"}
        </button>
      </div>
    </form>
  );
}
