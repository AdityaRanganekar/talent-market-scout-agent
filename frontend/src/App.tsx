import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";
import { ClarifyCard } from "./components/ClarifyCard";
import { MarketBriefView } from "./components/MarketBriefView";
import { PlanApprovalCard } from "./components/PlanApprovalCard";
import { RequestForm } from "./components/RequestForm";
import {
  checkHealth,
  extractApiError,
  resumeScoutRun,
  startScoutRun,
} from "./services/api";
import type { ResumePlanValue, ScoutRunResponse } from "./types/scout";

type ActiveView = "request" | "clarify" | "plan_approval" | "brief";
type HealthStatus = "checking" | "online" | "offline";

function getInitialUserId(): string {
  try {
    const existing = localStorage.getItem("tms_user_id");
    if (existing && existing.trim()) {
      return existing.trim();
    }
    const generated = `csm-${Math.random().toString(36).slice(2, 8)}`;
    localStorage.setItem("tms_user_id", generated);
    return generated;
  } catch {
    return "web_user";
  }
}

function getInitialTheme(): "light" | "dark" {
  try {
    return localStorage.getItem("tms_theme") === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

export default function App() {
  const [theme, setTheme] = useState<"light" | "dark">(getInitialTheme);
  const [healthStatus, setHealthStatus] = useState<HealthStatus>("checking");

  const [rawRequest, setRawRequest] = useState("");
  const [currency, setCurrency] = useState("");
  const [userId, setUserId] = useState(getInitialUserId);
  const [requirePlanApproval, setRequirePlanApproval] = useState(false);

  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [runResponse, setRunResponse] = useState<ScoutRunResponse | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    try {
      localStorage.setItem("tms_theme", theme);
    } catch {
      // Ignore storage errors in restricted browsing contexts.
    }
  }, [theme]);

  useEffect(() => {
    try {
      if (userId.trim()) {
        localStorage.setItem("tms_user_id", userId.trim());
      }
    } catch {
      // Ignore storage errors.
    }
  }, [userId]);

  useEffect(() => {
    let active = true;
    checkHealth()
      .then((res) => {
        if (active) {
          setHealthStatus(res.status === "ok" ? "online" : "offline");
        }
      })
      .catch(() => {
        if (active) {
          setHealthStatus("offline");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  let activeView: ActiveView = "request";
  if (runResponse?.status === "completed" && runResponse.market_brief_json) {
    activeView = "brief";
  } else if (runResponse?.status === "interrupted" && runResponse.interrupt_payload) {
    activeView =
      runResponse.interrupt_payload.pause_type === "clarification" ? "clarify" : "plan_approval";
  }

  const handleStart = async () => {
    setErrorMsg(null);
    setIsLoading(true);
    try {
      const response = await startScoutRun({
        raw_request: rawRequest.trim(),
        user_id: userId.trim() || "web_user",
        explicit_currency: currency || null,
        require_plan_approval: requirePlanApproval,
      });
      setRunResponse(response);
      setHealthStatus("online");
    } catch (err) {
      setErrorMsg(extractApiError(err));
    } finally {
      setIsLoading(false);
    }
  };

  const handleResume = async (resumeValue: string | ResumePlanValue) => {
    if (!runResponse) return;
    setErrorMsg(null);
    setIsLoading(true);
    try {
      const response = await resumeScoutRun({
        thread_id: runResponse.thread_id,
        resume_value: resumeValue,
      });
      setRunResponse(response);
    } catch (err) {
      setErrorMsg(extractApiError(err));
    } finally {
      setIsLoading(false);
    }
  };

  const handleReset = () => {
    setRunResponse(null);
    setErrorMsg(null);
  };

  const healthLabel =
    healthStatus === "online"
      ? "API Online"
      : healthStatus === "offline"
        ? "API Offline"
        : "Checking";

  const currentStep =
    activeView === "request" ? 0 : activeView === "clarify" || activeView === "plan_approval" ? 1 : 2;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-[var(--border-hairline)] bg-[var(--bg-surface)]">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 h-14 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="text-sm font-semibold tracking-tight text-[var(--ink-primary)]">
              Talent Market Scout
            </span>
            <span className="h-3.5 w-px bg-[var(--border-hairline)]" aria-hidden="true" />
            <span
              className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium"
              style={
                healthStatus === "online"
                  ? {
                      color: "var(--pos-text)",
                      backgroundColor: "var(--pos-bg)",
                      borderColor: "var(--pos-border)",
                    }
                  : healthStatus === "offline"
                    ? {
                        color: "var(--danger-text)",
                        backgroundColor: "var(--danger-bg)",
                        borderColor: "var(--danger-border)",
                      }
                    : {
                        color: "var(--ink-muted)",
                        backgroundColor: "var(--bg-subtle)",
                        borderColor: "var(--border-hairline)",
                      }
              }
            >
              <span
                className="h-1.5 w-1.5 rounded-full"
                style={{
                  backgroundColor:
                    healthStatus === "online"
                      ? "var(--pos-text)"
                      : healthStatus === "offline"
                        ? "var(--danger-text)"
                        : "var(--ink-muted)",
                }}
              />
              {healthLabel}
            </span>
          </div>

          <button
            type="button"
            onClick={() => setTheme((prev) => (prev === "light" ? "dark" : "light"))}
            aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--ink-primary)] transition-colors"
          >
            {theme === "light" ? (
              <>
                <Moon size={13} strokeWidth={1.5} />
                Dark
              </>
            ) : (
              <>
                <Sun size={13} strokeWidth={1.5} />
                Light
              </>
            )}
          </button>
        </div>
      </header>

      <main className="flex-1 w-full max-w-4xl mx-auto px-4 sm:px-6 py-8 space-y-5">
        {isLoading || activeView !== "request" ? (
          <nav aria-label="Analysis steps" className="flex items-center gap-2 text-xs">
            {["Request", "Review", "Brief"].map((label, idx) => {
              const isCurrent = idx === currentStep;
              return (
                <div key={label} className="flex items-center gap-2">
                  {idx > 0 ? <span className="text-[var(--ink-muted)]">/</span> : null}
                  <span
                    className={isCurrent ? "font-semibold" : "text-[var(--ink-muted)]"}
                    style={isCurrent ? { color: "var(--accent-data)" } : undefined}
                  >
                    {label}
                  </span>
                </div>
              );
            })}
          </nav>
        ) : null}

        {errorMsg ? (
          <div
            role="alert"
            className="rounded-xl border px-4 py-3 text-sm"
            style={{
              borderColor: "var(--danger-border)",
              backgroundColor: "var(--danger-bg)",
              color: "var(--danger-text)",
            }}
          >
            {errorMsg}
          </div>
        ) : null}

        {activeView === "request" ? (
          <RequestForm
            rawRequest={rawRequest}
            onRawRequestChange={setRawRequest}
            currency={currency}
            onCurrencyChange={setCurrency}
            userId={userId}
            onUserIdChange={setUserId}
            requirePlanApproval={requirePlanApproval}
            onRequirePlanApprovalChange={setRequirePlanApproval}
            isLoading={isLoading}
            onSubmit={handleStart}
          />
        ) : null}

        {activeView === "clarify" &&
        runResponse?.interrupt_payload?.pause_type === "clarification" ? (
          <ClarifyCard
            threadId={runResponse.thread_id}
            interrupt={runResponse.interrupt_payload}
            isLoading={isLoading}
            onSubmitAnswer={(ans) => handleResume(ans)}
            onStartOver={handleReset}
          />
        ) : null}

        {activeView === "plan_approval" &&
        runResponse?.interrupt_payload?.pause_type === "plan_approval" ? (
          <PlanApprovalCard
            threadId={runResponse.thread_id}
            interrupt={runResponse.interrupt_payload}
            isLoading={isLoading}
            onApprove={(val) => handleResume(val)}
            onStartOver={handleReset}
          />
        ) : null}

        {activeView === "brief" && runResponse?.market_brief_json ? (
          <MarketBriefView
            threadId={runResponse.thread_id}
            brief={runResponse.market_brief_json}
            markdown={runResponse.market_brief_md ?? ""}
            metrics={runResponse.computed_metrics}
            runNotes={runResponse.run_notes}
            apiErrors={runResponse.api_errors}
            onReset={handleReset}
          />
        ) : null}
      </main>
    </div>
  );
}
