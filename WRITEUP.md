# Talent Market Scout Agent — 1-Page Architectural Write-Up

## 1. Architecture

The Talent Market Scout Agent is a 10-node **LangGraph `StateGraph`** (`compile_scout_graph` in [src/graph/workflow.py](src/graph/workflow.py)) separating probabilistic LLM reasoning from deterministic Python analytics. Shared state is typed in `ScoutState` ([src/state.py](src/state.py)), pairing explicit list replacement on `run_notes` and `api_errors` (preventing retry accumulation) with an `operator.add` reducer on `batch_skill_extractions` for parallel fan-in.

1. **Intake & Clarity Gate:** `intake_node` extracts structured intake fields (`IntakeExtraction`) and reads cross-session preferences from `InMemoryStore`; `assess_clarity_node` checks request specificity and routes via `route_clarity`.
2. **Planning & Approval:** `plan_search_node` emits a `SearchPlan` (1–3 title variants, location, ISO-2 country code, 30-day window, `target_postings=60`), saves resolved markets into `InMemoryStore`, and routes via `route_plan_approval`.
3. **Multi-Provider Retrieval:** `fetch_postings_node` binds `@tool` `search_jobs` ([src/tools/jobs.py](src/tools/jobs.py)) to query **JobDataLake** with automatic failover to **RapidAPI JSearch (`/search-v2`)**, normalizing both into one 12-key schema before two-stage deduplication (`(source, id)` + SHA-256 `title|company|location`).
4. **Parallel Fan-Out & Pure-Python Analytics:** Above `MIN_POSTINGS=15`, `route_posting_count` invokes `dispatch_batches` via LangGraph `Send` (`BATCH_SIZE=35`, `MAX_CONCURRENCY=3`) into `analyze_batch_node`. `aggregate_metrics_node` computes all metrics in pure Python (`src/analysis/`): hourly (`2,080x`) and monthly (`12x`) annualization, INR-pivot static FX conversion, linear-interpolation `P25`/`Median`/`P75`, canonical DF skill counting (125+ aliases), recency buckets (`0-7d`, `8-14d`, `15-30d`), and deterministic `High`/`Medium`/`Low` confidence tags.
5. **Grounded Synthesis:** `write_brief_node` enforces deterministic post-guardrails on `MarketBrief` and renders Markdown (`renderer.py`). FastAPI ([src/api/app.py](src/api/app.py)) serves requests on `--workers 1` via `asyncio.to_thread` alongside a 4-state React/TypeScript SPA (`frontend/`).

## 2. Human-in-the-Loop

Both HITL checkpoints use LangGraph's modern **`interrupt()` + `Command(resume=...)`** protocol backed by `MemorySaver`, avoiding deprecated `interrupt_before` / `interrupt_after` breakpoints:

- **Pause #1 — Clarification (`clarify_node`):** Fires only when `is_clear=False` (generic titles like `"Engineer"`, broad states like `"Texas"`, or missing location), surfacing 1–3 focused questions via `ClarityAssessment`. Clear inputs (`"Data Analyst, Bangalore"`) bypass Pause #1 (`questions_asked == []`). Resuming on the same `thread_id` invokes `ClarificationResolution` with vague-answer defaults so runs never re-interrupt infinitely.
- **History-Aware Clarification Hints (`InMemoryStore`):** Namespace `("user_preferences", user_id)` / `"defaults"` stores `currency` (auto-applied across threads) and an MRU list of up to `3` `recent_locations`. Critically, `intake_node` never silently auto-fills a missing location—omitted-location requests still pause and display `(Recently searched: ...)` inline hints.
- **Pause #2 — Plan Approval (`review_plan_node`):** Triggered when `require_plan_approval=True` (`--approve-plan`), letting recruiters approve or edit `SearchPlan` fields before any external query. Validated edits synchronize `role`, `location`, unlocked `currency`, and clamped `per_page` (`[10, 100]`).

## 3. Failure Modes (What Can Still Go Wrong)

While 29 offline `pytest` cases guard against crashes—capping `broaden_search_node` at `MAX_RETRIES=2`, failing over from JobDataLake to JSearch on `429`/timeouts, falling back from `gemini-3.5-flash-lite` to `gemini-3.1-flash-lite`, and enforcing zero-disclosure guardrails—four real failure modes remain:

- **Truncated Descriptions & Skill Blind Spots:** Batch prompts clip each posting to `600` characters to fit free-tier token budgets, and regex fallback (`extract_skills_regex`) only matches our 125-alias dictionary. Skills buried late in long descriptions or emerging niche tools outside the alias map are undercounted.
- **Salary Sparsity & Period/FX Drift:** In markets with low pay transparency (e.g., `0/37` disclosed in Bangalore), the agent refuses to invent bands and marks Compensation `Low`, limiting pricing utility. When providers omit `salary_period`, heuristic annualization and static `STATIC_FX_TO_INR` rates can drift from live market pay.
- **Process-Local State Loss:** `MemorySaver` and `InMemoryStore` live in single-worker RAM (`--workers 1`), so a Render restart or idle sleep wipes active interrupted `thread_id`s and saved preferences.
- **Uncooperative Clarifications & Sparse Niches:** Because `clarify_node` deliberately avoids infinite re-prompt loops, a vague Pause #1 reply falls back to broad defaults; combined with niche roles that still yield `< 15` postings after two broadenings, insights become directional (`Low` confidence) rather than statistically tight.

## 4. What's Next

1. **Durable Storage (`PostgresSaver`):** Replace in-memory `MemorySaver` and `InMemoryStore` with Postgres-backed persistence to survive container restarts and unlock multi-worker horizontal scaling.
2. **Live FX & Dynamic Taxonomy:** Replace `STATIC_FX_TO_INR` with cached daily FX rates and add semantic skill clustering beyond the 125+ alias dictionary while preserving deterministic DF counting.
3. **Full-Text Enrichment & Streaming:** Fetch detail endpoints when summary feeds omit salaries or full descriptions, and stream node progress via SSE into the React UI.
