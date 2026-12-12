import type { FormEvent } from "react";

interface RequestFormProps {
  rawRequest: string;
  onRawRequestChange: (value: string) => void;
  currency: string;
  onCurrencyChange: (value: string) => void;
  userId: string;
  onUserIdChange: (value: string) => void;
  requirePlanApproval: boolean;
  onRequirePlanApprovalChange: (value: boolean) => void;
  isLoading: boolean;
  onSubmit: () => void;
}

const PRESETS = ["Data Analyst, Bangalore", "Engineer, Texas"];

const CURRENCY_OPTIONS = [
  { value: "", label: "Auto (Store / Country)" },
  { value: "USD", label: "USD — US Dollar" },
  { value: "INR", label: "INR — Indian Rupee" },
  { value: "GBP", label: "GBP — British Pound" },
  { value: "EUR", label: "EUR — Euro" },
  { value: "CAD", label: "CAD — Canadian Dollar" },
  { value: "AUD", label: "AUD — Australian Dollar" },
  { value: "SGD", label: "SGD — Singapore Dollar" },
];

export function RequestForm({
  rawRequest,
  onRawRequestChange,
  currency,
  onCurrencyChange,
  userId,
  onUserIdChange,
  requirePlanApproval,
  onRequirePlanApprovalChange,
  isLoading,
  onSubmit,
}: RequestFormProps) {
  const canSubmit = rawRequest.trim().length > 0 && !isLoading;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (canSubmit) {
      onSubmit();
    }
  };

  return (
    <form onSubmit={handleSubmit} className="tms-card rounded-xl p-6 sm:p-8 space-y-6">
      <div>
        <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-[var(--ink-primary)]">
          Talent Market Intelligence
        </h1>
        <p className="mt-1.5 text-sm text-[var(--ink-secondary)]">
          Enter a role and target market to analyze live demand, annualized compensation, and
          required skills.
        </p>
      </div>

      <div className="space-y-2.5">
        <label
          htmlFor="raw-request-input"
          className="block text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]"
        >
          Hiring Request
        </label>
        <input
          id="raw-request-input"
          type="text"
          value={rawRequest}
          onChange={(e) => onRawRequestChange(e.target.value)}
          placeholder="e.g., Data Analyst, Bangalore or Engineer, Texas"
          disabled={isLoading}
          className="tms-input w-full rounded-lg px-4 py-3 text-base transition-colors disabled:opacity-60"
        />
        <div className="flex flex-wrap items-center gap-2 pt-0.5">
          <span className="text-xs text-[var(--ink-muted)]">Examples:</span>
          {PRESETS.map((preset) => (
            <button
              key={preset}
              type="button"
              disabled={isLoading}
              onClick={() => onRawRequestChange(preset)}
              className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--ink-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--ink-primary)] transition-colors disabled:opacity-50"
            >
              {preset}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-1 items-start">
        <div className="space-y-1.5">
          <label
            htmlFor="currency-select"
            className="block text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]"
          >
            Reporting Currency
          </label>
          <select
            id="currency-select"
            value={currency}
            onChange={(e) => onCurrencyChange(e.target.value)}
            disabled={isLoading}
            className="tms-input w-full rounded-lg px-3 py-2 text-sm disabled:opacity-60"
          >
            {CURRENCY_OPTIONS.map((opt) => (
              <option key={opt.value || "auto"} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="user-id-input"
            className="block text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]"
          >
            Profile ID (Memory)
          </label>
          <input
            id="user-id-input"
            type="text"
            value={userId}
            onChange={(e) => onUserIdChange(e.target.value)}
            disabled={isLoading}
            placeholder="web_user"
            className="tms-input w-full rounded-lg px-3 py-2 text-sm font-mono tabular-nums disabled:opacity-60"
          />
          <p className="text-xs text-[var(--ink-muted)]">Remembers currency &amp; recent markets</p>
        </div>

        <div className="space-y-1.5">
          <span className="block text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
            Plan Approval
          </span>
          <div className="flex items-center justify-between rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-3 py-2">
            <span className="text-sm text-[var(--ink-primary)]">Review before fetch</span>
            <button
              type="button"
              role="switch"
              aria-checked={requirePlanApproval}
              aria-label="Toggle search plan approval before fetching"
              disabled={isLoading}
              onClick={() => onRequirePlanApprovalChange(!requirePlanApproval)}
              className="relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border transition-colors disabled:opacity-60"
              style={{
                backgroundColor: requirePlanApproval ? "var(--accent-data)" : "var(--bg-subtle)",
                borderColor: requirePlanApproval ? "var(--accent-data)" : "var(--border-strong)",
              }}
            >
              <span
                className="inline-block h-3.5 w-3.5 rounded-full bg-white transition-transform"
                style={{
                  transform: requirePlanApproval ? "translateX(18px)" : "translateX(2px)",
                }}
              />
            </button>
          </div>
        </div>
      </div>

      <div className="pt-2 flex items-center justify-end">
        <button
          type="submit"
          disabled={!canSubmit}
          className="tms-cta rounded-lg px-5 py-2.5 text-sm font-medium"
        >
          {isLoading ? "Analyzing live market postings..." : "Run Market Analysis"}
        </button>
      </div>
    </form>
  );
}
