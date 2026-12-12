import { useState, type FormEvent } from "react";
import type { ClarificationInterrupt } from "../types/scout";

interface ClarifyCardProps {
  threadId: string;
  interrupt: ClarificationInterrupt;
  isLoading: boolean;
  onSubmitAnswer: (answer: string) => void;
  onStartOver: () => void;
}

export function ClarifyCard({
  threadId,
  interrupt,
  isLoading,
  onSubmitAnswer,
  onStartOver,
}: ClarifyCardProps) {
  const [answer, setAnswer] = useState("");
  const canSubmit = answer.trim().length > 0 && !isLoading;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (canSubmit) {
      onSubmitAnswer(answer.trim());
    }
  };

  return (
    <form onSubmit={handleSubmit} className="tms-card rounded-xl p-6 sm:p-8 space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-hairline)] pb-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-[var(--ink-primary)]">
            Clarification Required
          </h2>
          {interrupt.reason ? (
            <p className="mt-1 text-sm text-[var(--ink-secondary)]">{interrupt.reason}</p>
          ) : null}
        </div>
        <span className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-1 text-xs font-mono tabular-nums text-[var(--ink-muted)]">
          thread: {threadId.slice(0, 8)}
        </span>
      </div>

      <div className="space-y-3">
        <p className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
          Clarifying Questions
        </p>
        <ol className="space-y-2.5 pl-5 list-decimal text-sm text-[var(--ink-primary)]">
          {interrupt.questions.map((question, idx) => (
            <li key={idx} className="leading-relaxed">
              {question}
            </li>
          ))}
        </ol>
      </div>

      <div className="space-y-2">
        <label
          htmlFor="clarification-answer"
          className="block text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]"
        >
          Your Response
        </label>
        <textarea
          id="clarification-answer"
          rows={3}
          value={answer}
          onChange={(e) => setAnswer(e.target.value)}
          disabled={isLoading}
          placeholder="e.g., Software Engineer in Austin, Texas, mid-level"
          className="tms-input w-full rounded-lg px-4 py-2.5 text-sm leading-relaxed disabled:opacity-60"
        />
        <p className="text-xs text-[var(--ink-muted)]">
          Answer one or all questions, or type &apos;any&apos; to apply documented defaults.
        </p>
      </div>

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
          disabled={!canSubmit}
          className="tms-cta rounded-lg px-5 py-2.5 text-sm font-medium"
        >
          {isLoading ? "Resuming analysis..." : "Submit & Continue"}
        </button>
      </div>
    </form>
  );
}
